"""Render the human-readable run report from measured results."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .. import config


def render(state: dict) -> str:
    run = state["run"]
    lines: list[str] = []
    add = lines.append

    status = run.get("status", "unknown")
    duration = run.get("duration_s", 0.0)
    add(f"# Kestrel Readiness Report - `{run['run_id']}`")
    add("")
    add(f"**Status:** {status}  |  **Mode:** {run.get('mode')}  |  "
        f"**Trigger:** {run.get('trigger')}  |  **Duration:** {duration:.1f} s")
    add("")

    if state.get("headline"):
        add(f"> {state['headline']}")
        add("")

    add("## Robot and task")
    add("- Kestrel K1 quadruped (12 DOF, MuJoCo)")
    add("- Task: walk 2.0 m forward within the 8 s episode without falling; "
        "recover from any push within 2.5 s")
    add("")

    baseline = state.get("baseline", {})
    add("## Baseline policy")
    add(f"- Version: `{baseline.get('version', 'baseline-cpg-v1')}` "
        f"(sha256 `{baseline.get('sha256', '')[:16]}`, immutable)")
    nominal = baseline.get("nominal", {})
    add(f"- Nominal: pass rate {nominal.get('pass_rate', 0) * 100:.0f}%, "
        f"mean distance {nominal.get('mean_distance_m', 0):.2f} m, "
        f"mean peak tilt {nominal.get('mean_max_tilt_deg', 0):.1f} deg")
    add(f"- Integrity: {'verified' if baseline.get('verified') else 'FAILED'}")
    add("")

    search = state.get("search", {})
    add("## Autonomous stress testing")
    add(f"- Experiments: {search.get('experiments', 0)}  |  "
        f"Failures: {search.get('failures', 0)}  |  "
        f"Reasons: {search.get('reasons', {})}")
    add("")
    add("### Failure boundaries (baseline)")
    add("| Line | Survives up to | Fails from | Probes |")
    add("|---|---|---|---|")
    for boundary in search.get("boundaries", []):
        add(f"| {boundary['label']} | {boundary.get('survives_up_to')} | "
            f"{boundary.get('fails_from')} | {boundary.get('probes')} |")
    add("")

    attempts = state.get("attempts", [])
    if attempts:
        add("## Training and verification")
        for attempt in attempts:
            training = attempt.get("training", {})
            add(f"### Attempt {attempt['attempt']} - `{attempt['candidate']}`")
            add(f"- Training: {training.get('timesteps', 0)} timesteps, "
                f"{training.get('wall_s', 0)} s, status `{training.get('status')}`, "
                f"pool {training.get('pool_size', 0)}")
            verification = attempt.get("verification", {})
            suites = verification.get("suites", {})
            add("")
            add("| Suite | n | Baseline pass | Candidate pass | Fixed | Broken | McNemar p |")
            add("|---|---|---|---|---|---|---|")
            for name, table in suites.items():
                add(f"| {name} | {table['n']} | {table['baseline_pass']} | "
                    f"{table['candidate_pass']} | {table['fixed']} | {table['broken']} | "
                    f"{table['mcnemar_p']} |")
            add("")
            for check, detail in verification.get("checks", {}).items():
                mark = "x" if detail.get("ok") else " "
                extra = {k: v for k, v in detail.items() if k != "ok"}
                add(f"- [{mark}] **{check}** - {extra}")
            add("")
            verdict = "PROMOTED" if attempt.get("promoted") else "REJECTED"
            add(f"**Verdict:** {verdict}")
            add("")

    replay = state.get("replay", {})
    if replay:
        add("## Replay")
        add(f"- Replayed {replay.get('replayed', 0)} experiments; "
            f"{replay.get('identical', 0)} identical, {replay.get('mismatches', 0)} mismatches")
        add("")

    budget = state.get("budget", {})
    add("## Budget and safety")
    add(f"- Experiments used: {budget.get('experiments_used', 0)} / {budget.get('max_experiments', 0)}")
    add(f"- Training steps: {budget.get('training_steps_used', 0)} / {budget.get('max_training_steps', 0)}")
    add(f"- Wall clock: {budget.get('wall_s', 0)} s / {budget.get('max_run_wall_s', 0)} s")
    add(f"- Kill switch engaged during run: {state.get('kill_engaged', False)}")
    add("")

    if state.get("errors"):
        add("## Errors")
        for error in state["errors"]:
            add(f"- {error}")
        add("")

    add("## Honest limits")
    add("- The robot is simulated; no physical hardware was used.")
    add("- Passing the gate means the candidate beat the baseline on these suites, "
        "not that it is safe on every floor.")
    add("- Verification scenarios are generated from the failures the search found; "
        "a failure mode the search never probes is not covered.")
    add("")
    return "\n".join(lines)


def write(state: dict) -> Path:
    config.ensure_dirs()
    run_id = state["run"]["run_id"]
    path = config.REPORTS_DIR / f"{run_id}.md"
    path.write_text(render(state), encoding="utf-8")
    (config.REPORTS_DIR / f"{run_id}.json").write_text(
        json.dumps(state, indent=2, default=str), encoding="utf-8"
    )
    return path
