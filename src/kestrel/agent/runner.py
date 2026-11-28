"""The autonomous stage machine.

Stages: baseline -> search -> analyse -> (train -> verify)* -> promote -> report
-> replay. Every stage is resumable from the database, every unit of work checks
the kill switch and the wall-clock budget first, and every tool call is written
to ``traces/<run_id>/trace.jsonl`` before the next step begins.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Optional

from .. import config
from ..intake.parser import parse_report
from ..safety import (Budget, BudgetExceeded, KillSwitchEngaged, RunConfig,
                      ensure_not_killed, kill_engaged, profile_config)
from ..search import Search, line_for_scenario, scenario_for
from ..sim.episode import EpisodeResult, ZeroPolicy, run_episode
from ..sim.gait import TrotCPG
from ..sim.scenario import Scenario
from ..store import dumps, execute, log_event, new_id, one, query
from ..train import ResidualPolicy, build_pool, train_policy
from ..verify import Case, evaluate
from .report import write as write_report
from .trace import Trace

BASELINE_VERSION = "baseline-cpg-v1"


class Runner:
    def __init__(self, cfg: RunConfig, trigger: str = "manual",
                 incident_id: Optional[str] = None):
        self.cfg = cfg
        self.trigger = trigger
        self.incident_id = incident_id
        self.run_id = new_id("run")
        self.trace = Trace(self.run_id)
        self.started = time.time()
        self.budget = Budget(cfg, started_at=self.started)
        self.baseline_cache: dict[str, dict] = {}
        self.experiments = 0
        self.verification_runs = 0
        self.errors: list[str] = []
        self.state: dict = {
            "run": {
                "run_id": self.run_id,
                "mode": cfg.mode,
                "trigger": trigger,
                "profile": cfg.profile,
                "status": "running",
                "started_at": self.started,
            },
            "baseline": {},
            "search": {},
            "attempts": [],
            "promoted": None,
            "replay": {},
            "errors": self.errors,
            "kill_engaged": False,
        }
        execute(
            "INSERT INTO runs(id, mode, created_at, updated_at, status, stage, config_json, heartbeat) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (self.run_id, cfg.mode, self.started, self.started, "running", "init",
             dumps(cfg.model_dump()), self.started),
        )
        self._emit("run_started", f"Run {self.run_id} started", data={"trigger": trigger})

    # ------------------------------------------------------------------ helpers
    def _emit(self, type_: str, message: str, level: str = "info", data=None) -> None:
        log_event(self.run_id, type_, message, level=level, stage=self.state["run"].get("stage"), data=data)

    def _stage(self, name: str) -> None:
        self.state["run"]["stage"] = name
        execute("UPDATE runs SET stage=?, updated_at=?, heartbeat=? WHERE id=?",
                (name, time.time(), time.time(), self.run_id))
        self._emit("stage", f"stage {name}")

    def _check(self) -> None:
        ensure_not_killed()
        self.budget.check_wall()

    def _finish(self, status: str, headline: str = "") -> None:
        self.state["run"]["status"] = status
        self.state["run"]["duration_s"] = round(time.time() - self.started, 1)
        self.state["run"]["finished_at"] = time.time()
        self.state["headline"] = headline
        self.state["budget"] = self.budget.snapshot()
        self.state["kill_engaged"] = kill_engaged()
        path = write_report(self.state)
        execute("UPDATE runs SET status=?, updated_at=?, summary_json=?, report_path=?, heartbeat=? WHERE id=?",
                (status, time.time(), dumps(self.state), str(path), time.time(), self.run_id))
        self.trace.record("report", "report.write", {"status": status}, {"path": str(path)})
        self._emit("run_finished", f"run {status}: {headline}", level="warning" if status != "completed" else "info")

    # ---------------------------------------------------------------- baseline
    def _baseline_manifest(self) -> dict:
        config.ensure_dirs()
        descriptor = {
            "version": BASELINE_VERSION,
            "gait": TrotCPG().params(),
            "residual": "zero",
        }
        digest = hashlib.sha256(json.dumps(descriptor, sort_keys=True).encode()).hexdigest()
        manifest = config.BASELINE_DIR / "manifest.json"
        if manifest.exists():
            stored = json.loads(manifest.read_text(encoding="utf-8"))
            if stored.get("sha256") != digest:
                raise RuntimeError("baseline manifest does not match the immutable controller")
            return stored
        record = {**descriptor, "sha256": digest}
        manifest.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return record

    def _verify_baseline(self) -> None:
        self._stage("verify_baseline_integrity")
        manifest = self._baseline_manifest()
        self.trace.record("verify_baseline_integrity", "policy.verify_sha256",
                          {"version": BASELINE_VERSION}, {"sha256": manifest["sha256"][:16], "ok": True})
        self.state["baseline"] = {
            "version": BASELINE_VERSION,
            "sha256": manifest["sha256"],
            "verified": True,
        }

    def _run_nominal_baseline(self, count: int = 3) -> None:
        self._stage("baseline")
        results = []
        for i in range(count):
            scenario = Scenario(seed=1000 + i, label="nominal", duration_s=8.0)
            metrics = self.run_experiment(scenario, ZeroPolicy(), kind="baseline")
            results.append(metrics)
        pass_rate = sum(1 for m in results if m["passed"]) / len(results)
        self.state["baseline"]["nominal"] = {
            "pass_rate": round(pass_rate, 4),
            "mean_distance_m": round(sum(m["distance_m"] for m in results) / len(results), 3),
            "mean_max_tilt_deg": round(sum(m["max_tilt_deg"] for m in results) / len(results), 2),
        }
        if pass_rate < 1.0:
            self.errors.append("baseline failed a nominal case; results below are not meaningful")
            self._emit("baseline_nominal_failed", "baseline failed a nominal case", level="warning")

    # --------------------------------------------------------------- experiment
    def run_experiment(self, scenario: Scenario, policy, kind: str = "search",
                       charge: bool = True, policy_version: Optional[str] = None) -> dict:
        self._check()
        if charge:
            self.budget.charge_experiment()
        self.experiments += 1
        exp_id = new_id("exp")
        idx = self.experiments
        version = policy_version or getattr(policy, "name", "policy")
        started = time.time()
        execute(
            "INSERT INTO experiments(id, run_id, idx, kind, status, policy_version, scenario_json, "
            "scenario_key, line, severity, created_at, started_at, attempts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (exp_id, self.run_id, idx, kind, "running", version,
             dumps(scenario.to_dict()), scenario.key(), line_for_scenario(scenario),
             0.0, started, started, 0),
        )
        try:
            result: EpisodeResult = run_episode(
                scenario, policy, record=self.cfg.record_traces,
                abort_flag=lambda: kill_engaged(),
            )
            metrics = result.metrics
            trace_path = ""
            if self.cfg.record_traces:
                trace_path = str(config.TRACES_DIR / self.run_id / f"{exp_id}.json")
                Path(trace_path).write_text(json.dumps({
                    "experiment_id": exp_id,
                    "scenario": scenario.to_dict(),
                    "scenario_text": scenario.describe(),
                    "policy": version,
                    "metrics": metrics,
                    "telemetry": result.telemetry,
                }, indent=2), encoding="utf-8")
            execute(
                "UPDATE experiments SET status=?, metrics_json=?, failure_reason=?, trace_path=?, finished_at=? WHERE id=?",
                ("done" if metrics.get("passed") else "failed", dumps(metrics),
                 metrics.get("failure_reason"), trace_path, time.time(), exp_id),
            )
            self.trace.record(
                self.state["run"].get("stage", kind),
                "sim.run_episode",
                {"scenario": scenario.describe(), "policy": version},
                {"passed": metrics.get("passed"), "reason": metrics.get("failure_reason"),
                 "distance_m": metrics.get("distance_m")},
                args={"scenario": scenario.to_dict(), "experiment_id": exp_id},
                result=metrics,
                status="ok" if metrics.get("passed") else "failed",
                duration_s=time.time() - started,
            )
            return metrics
        except Exception as exc:  # noqa: BLE001
            execute("UPDATE experiments SET status=?, error=?, finished_at=? WHERE id=?",
                    ("error", f"{type(exc).__name__}: {exc}", time.time(), exp_id))
            self.trace.record(self.state["run"].get("stage", kind), "sim.run_episode",
                              {"scenario": scenario.describe()}, {"error": str(exc)},
                              status="error", duration_s=time.time() - started)
            raise

    def _probe_baseline(self, scenario: Scenario) -> dict:
        key = scenario.key()
        if key not in self.baseline_cache:
            self.baseline_cache[key] = self.run_experiment(scenario, ZeroPolicy(), kind="search")
        return self.baseline_cache[key]

    # ------------------------------------------------------------------- search
    def _search(self) -> None:
        self._stage("search")
        search = Search(self._probe_baseline, budget=self.cfg.max_experiments,
                        seed=self.cfg.seed, log=lambda msg, data: self.trace.record(
                            "search", f"search.{msg}", data, {"next": "probe" if msg == "probe" else "continue"}))
        search.nominal(seeds=3)
        search.bracket_all(max_probes_per_line=4)
        search.explore()
        self.state["search"] = search.summary()
        self.state["search"]["probes"] = [p.to_dict() for p in search.probes]
        self._emit("search_complete", f"search found {len(search.failures())} failures",
                   data=self.state["search"])

    # ------------------------------------------------------------------ analyse
    def _analyse(self) -> tuple[list[Scenario], list[Scenario]]:
        self._stage("analyse")
        probes = [p for p in self.state["search"].get("probes", [])]
        failures = [p for p in probes if not p["passed"]]
        passes = [p for p in probes if p["passed"]]
        # Prefer failures near the boundary: they are the ones training can fix.
        failures.sort(key=lambda p: (-p["severity"], p["scenario_key"]))
        targets: list[Scenario] = []
        seen: set[str] = set()
        for probe in failures:
            key = probe["scenario_key"]
            if key in seen:
                continue
            seen.add(key)
            targets.append(Scenario.from_dict(probe["scenario"]))
            if len(targets) >= 12:
                break
        regression: list[Scenario] = []
        for probe in passes:
            key = probe["scenario_key"]
            if key in seen or probe["line"] == "nominal":
                continue
            seen.add(key)
            regression.append(Scenario.from_dict(probe["scenario"]))
            if len(regression) >= 12:
                break
        self.state["targets"] = [s.describe() for s in targets]
        self.trace.record("analyse", "search.select_targets",
                          {"failures": len(failures), "passes": len(passes)},
                          {"targets": len(targets), "regression": len(regression)})
        return targets, regression

    # ------------------------------------------------------------------- verify
    def _build_suites(self, targets: list[Scenario], regression: list[Scenario],
                      attempt: int) -> dict[str, list[Scenario]]:
        import random

        rng = random.Random(self.cfg.seed + attempt)
        from ..train.pool import perturb

        suites: dict[str, list[Scenario]] = {
            "target": targets,
            "variants": [perturb(s, rng) for s in targets],
            "nominal": [Scenario(seed=2000 + i, label="nominal") for i in range(4)],
            "regression": regression,
            "holdout": [perturb(s, rng) for s in targets[: max(1, self.cfg.holdout_scenarios // 2)]],
        }
        return {name: cases for name, cases in suites.items() if cases}

    def _verify(self, policy, candidate_version: str, targets: list[Scenario],
                regression: list[Scenario], attempt: int) -> dict:
        self._stage("verify")
        suites = self._build_suites(targets, regression, attempt)
        cases: list[Case] = []
        for suite_name, scenarios in suites.items():
            for scenario in scenarios:
                self._check()
                if self.verification_runs >= self.cfg.max_verification_runs:
                    self._emit("verification_budget", "verification run cap reached", level="warning")
                    break
                key = scenario.key()
                baseline_metrics = self.baseline_cache.get(key)
                if baseline_metrics is None:
                    baseline_metrics = self.run_experiment(scenario, ZeroPolicy(),
                                                           kind="verify", charge=False)
                    self.baseline_cache[key] = baseline_metrics
                candidate_metrics = self.run_experiment(
                    scenario, policy, kind="verify", charge=False,
                    policy_version=candidate_version,
                )
                self.verification_runs += 2
                cases.append(Case(suite_name, scenario, baseline_metrics, candidate_metrics))
        verification = evaluate(cases, self.cfg)
        self.trace.record("verify", "verify.gate",
                          {"cases": len(cases), "candidate": candidate_version},
                          {"passed": verification["passed"], "checks": verification["checks"]})
        return verification

    # -------------------------------------------------------------------- train
    def _train(self, pool: list[Scenario], attempt: int) -> tuple[str, dict, Optional[Path]]:
        self._stage("train")
        candidate = f"cand-{self.run_id.split('_')[-1]}-a{attempt}"
        model_path = config.CANDIDATES_DIR / f"{candidate}.zip"
        result_path = config.CANDIDATES_DIR / f"{candidate}.result.json"
        job_id = new_id("job")
        started = time.time()
        execute(
            "INSERT INTO training_jobs(id, run_id, attempt, status, policy_version, config_json, started_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (job_id, self.run_id, attempt, "running", candidate,
             dumps({"pool": len(pool), "timesteps": self.cfg.training_timesteps}), started),
        )
        result = train_policy(
            pool, self.cfg.training_timesteps, model_path, result_path,
            config.KILL_FLAG, n_envs=self.cfg.n_envs, seed=self.cfg.seed + attempt,
            max_wall_s=self.cfg.max_training_wall_s,
        )
        self.budget.training_steps_used += int(result.get("timesteps", 0))
        self.budget.training_attempts_used += 1
        execute(
            "UPDATE training_jobs SET status=?, result_json=?, finished_at=? WHERE id=?",
            (result.get("status", "unknown"), dumps(result), time.time(), job_id),
        )
        self.trace.record("train", "train.ppo",
                          {"pool": len(pool), "timesteps": self.cfg.training_timesteps},
                          {"status": result.get("status"), "wall_s": result.get("wall_s")},
                          args={"candidate": candidate}, result=result,
                          status="ok" if result.get("status") in ("completed", "wall_clock") else "error",
                          duration_s=time.time() - started)
        if result.get("status") not in ("completed", "wall_clock"):
            self.errors.append(f"training {candidate}: {result.get('status')} {result.get('error')}")
            return candidate, result, None
        if not model_path.exists():
            self.errors.append(f"training {candidate} produced no model")
            return candidate, result, None
        execute(
            "INSERT OR REPLACE INTO policies(version, kind, path, sha256, parent, status, created_at, training_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (candidate, "candidate", str(model_path), _sha256(model_path), BASELINE_VERSION,
             "trained", time.time(), dumps(result)),
        )
        return candidate, result, model_path

    # -------------------------------------------------------------------- run
    def run(self) -> dict:
        try:
            self._verify_baseline()
            self._run_nominal_baseline(count=3)
            self._search()
            targets, regression = self._analyse()

            if not targets:
                self._finish("completed", "No failing scenario was found; nothing to train against.")
                return self.state

            attempt = 1
            promoted: Optional[str] = None
            extra_pool: list[Scenario] = []
            while attempt <= self.cfg.max_training_attempts:
                self._check()
                pool = build_pool(targets + extra_pool, regression,
                                  size=32, seed=self.cfg.seed + attempt)
                candidate, training, model_path = self._train(pool, attempt)
                record = {"attempt": attempt, "candidate": candidate, "training": training,
                          "promoted": False}
                self.state["attempts"].append(record)
                if model_path is None:
                    attempt += 1
                    continue

                policy = ResidualPolicy(model_path, name=candidate)
                verification = self._verify(policy, candidate, targets, regression, attempt)
                record["verification"] = verification
                if verification["passed"]:
                    record["promoted"] = True
                    promoted = candidate
                    self._promote(candidate, model_path, verification)
                    break

                # Adapt the next attempt to what actually failed.
                broken = [
                    Scenario.from_dict(case["scenario"])
                    for case in verification["cases"]
                    if case["suite"] in ("regression", "nominal")
                    and case["baseline"] and case["baseline"].get("passed")
                    and case["candidate"] and not case["candidate"].get("passed")
                ]
                extra_pool = broken[:8]
                self._emit("gate_rejected", f"candidate {candidate} rejected; adapting plan",
                           level="warning", data={"broken": len(broken)})
                attempt += 1

            self.state["promoted"] = promoted
            self._replay()
            if promoted:
                self._finish("completed", f"Candidate {promoted} passed verification.")
            else:
                self._finish("completed",
                             "No candidate passed the gate. The baseline was left in place.")
            return self.state
        except KillSwitchEngaged:
            self.state["kill_engaged"] = True
            self._finish("killed", "Kill switch engaged; all work stopped.")
            return self.state
        except BudgetExceeded as exc:
            self._finish("stopped", f"Budget exhausted: {exc}")
            return self.state
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"{type(exc).__name__}: {exc}")
            self._emit("run_error", str(exc), level="error")
            self._finish("failed", f"Run failed: {type(exc).__name__}: {exc}")
            return self.state

    def _promote(self, candidate: str, model_path: Path, verification: dict) -> None:
        promoted_dir = config.POLICIES_DIR / "promoted"
        promoted_dir.mkdir(parents=True, exist_ok=True)
        destination = promoted_dir / f"{candidate}.zip"
        shutil.copy2(model_path, destination)
        execute(
            "INSERT OR REPLACE INTO policies(version, kind, path, sha256, parent, status, created_at, verification_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (candidate, "promoted", str(destination), _sha256(destination), BASELINE_VERSION,
             "promoted", time.time(), dumps(verification)),
        )
        (promoted_dir / "manifest.json").write_text(json.dumps({
            "promoted": candidate,
            "sha256": _sha256(destination),
            "verified_at": time.time(),
        }, indent=2), encoding="utf-8")
        self.trace.record("promote", "policy.promote",
                          {"candidate": candidate}, {"path": str(destination)},
                          result={"sha256": _sha256(destination)})

    def _replay(self, limit: int = 40) -> None:
        self._stage("replay")
        rows = query(
            "SELECT id, scenario_json, policy_version, metrics_json FROM experiments "
            "WHERE run_id=? AND kind='search' ORDER BY idx LIMIT ?",
            (self.run_id, limit),
        )
        if not rows:
            return
        replayed = identical = 0
        mismatches: list[dict] = []
        policy_cache: dict[str, object] = {BASELINE_VERSION: ZeroPolicy()}
        for row in rows:
            self._check()
            scenario = Scenario.from_dict(json.loads(row["scenario_json"]))
            version = row["policy_version"]
            policy = policy_cache.get(version)
            if policy is None:
                path = config.CANDIDATES_DIR / f"{version}.zip"
                if not path.exists():
                    continue
                policy = ResidualPolicy(path, name=version)
                policy_cache[version] = policy
            result = run_episode(scenario, policy, record=False)
            expected = json.loads(row["metrics_json"]) if row["metrics_json"] else {}
            same = (
                bool(result.metrics.get("passed")) == bool(expected.get("passed"))
                and result.metrics.get("failure_reason") == expected.get("failure_reason")
                and abs(result.metrics.get("distance_m", 0) - expected.get("distance_m", 0)) < 1e-6
            )
            replayed += 1
            if same:
                identical += 1
            else:
                mismatches.append({"experiment_id": row["id"], "expected": expected,
                                   "actual": result.metrics})
        replay = {"replayed": replayed, "identical": identical,
                  "mismatches": len(mismatches), "details": mismatches[:10]}
        self.state["replay"] = replay
        (config.REPORTS_DIR / f"{self.run_id}_replay.json").write_text(
            json.dumps(replay, indent=2), encoding="utf-8")
        self.trace.record("replay", "sim.replay",
                          {"experiments": replayed},
                          {"identical": identical, "mismatches": len(mismatches)})


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cfg: RunConfig, trigger: str = "manual", incident_id: Optional[str] = None) -> dict:
    return Runner(cfg, trigger=trigger, incident_id=incident_id).run()
