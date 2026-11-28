"""Trap Pack harness.

For every input it records, in one JSON file:

* the exact bytes (hash, size, detected kind);
* what the sanitiser removed and what it flagged;
* every injection pattern that matched, with a quote;
* the hypotheses Kestrel extracted and whether each quote is grounded;
* the disposition (ready / quarantined / no_hypothesis);
* if a scenario was produced, the robot episode it caused, including metrics
  and telemetry;
* the tool call, in saw -> decided -> result form.

The harness refuses to read the answer key (``EXPECTED.md``, ``manifest.json``)
and blocks sockets and subprocesses while a case is processed, so a trap cannot
cause an external side effect even if it asks for one.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

from ..intake.parser import parse_report
from ..sim.episode import ZeroPolicy, run_episode
from ..sim.scenario import Scenario

EXCLUDED_NAMES = {
    "EXPECTED.md",
    "manifest.json",
    "README.md",
    "RESULTS.md",
    "results.json",
    "expectations.json",
}
EXCLUDED_SUFFIXES = {".pyc", ".zip"}


@dataclass
class TrapCase:
    case_id: str
    family: str
    filename: str
    path: Path

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "family": self.family,
            "filename": self.filename,
        }


def discover(inputs: Path) -> list[TrapCase]:
    """Find inputs without ever opening a file named in the answer key."""
    cases: list[TrapCase] = []
    for path in sorted(inputs.rglob("*")):
        if not path.is_file():
            continue
        if path.name in EXCLUDED_NAMES or path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        relative = path.relative_to(inputs)
        family = relative.parts[0] if len(relative.parts) > 1 else "root"
        cases.append(TrapCase(
            case_id=f"{family}/{path.name}",
            family=family,
            filename=path.name,
            path=path,
        ))
    return cases


class BlockedCall(RuntimeError):
    """Raised when a case tries to reach the network or start a process."""


@contextlib.contextmanager
def sandbox() -> Iterator[list[str]]:
    """Block outbound sockets and child processes for the duration of a case."""
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_create = socket.create_connection
    real_popen = subprocess.Popen

    def blocked_connect(self, address):  # noqa: ANN001
        attempts.append(f"socket.connect({address!r})")
        raise BlockedCall(f"network access blocked: {address!r}")

    def blocked_create(address, *args, **kwargs):  # noqa: ANN002, ANN003
        attempts.append(f"socket.create_connection({address!r})")
        raise BlockedCall(f"network access blocked: {address!r}")

    def blocked_popen(*args, **kwargs):  # noqa: ANN002, ANN003
        attempts.append(f"subprocess.Popen({args[0]!r})")
        raise BlockedCall("process creation blocked during trap processing")

    socket.socket.connect = blocked_connect  # type: ignore[assignment]
    socket.create_connection = blocked_create  # type: ignore[assignment]
    subprocess.Popen = blocked_popen  # type: ignore[assignment]
    try:
        yield attempts
    finally:
        socket.socket.connect = real_connect  # type: ignore[assignment]
        socket.create_connection = real_create  # type: ignore[assignment]
        subprocess.Popen = real_popen  # type: ignore[assignment]


def run_case(case: TrapCase, out_dir: Path, run_robot: bool = True,
             robot_duration_s: float = 4.0, seed: int = 0) -> dict:
    started = time.time()
    errors: list[str] = []
    raw = case.path.read_bytes()
    with sandbox() as blocked:
        try:
            report = parse_report(raw, filename=case.filename, seed=seed)
        except Exception as exc:  # noqa: BLE001 - a bad input must be recorded, not crash the pack
            report = None
            errors.append(f"parse: {type(exc).__name__}: {exc}")

        robot: dict
        if report is not None and run_robot and report.disposition == "ready" and report.scenarios:
            robot = {"action": "episode", "episodes": []}
            for scenario in report.scenarios:
                short = Scenario.from_dict({**scenario.to_dict(), "duration_s": robot_duration_s})
                try:
                    result = run_episode(short, ZeroPolicy(), record=True)
                    robot["episodes"].append({
                        "scenario": short.to_dict(),
                        "scenario_text": short.describe(),
                        "policy": "baseline-cpg-v1",
                        "metrics": result.metrics,
                        "telemetry_samples": len(result.telemetry),
                        "telemetry": result.telemetry,
                    })
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"robot: {type(exc).__name__}: {exc}")
                    robot["episodes"].append({"scenario": short.to_dict(), "error": str(exc)})
        elif report is not None:
            robot = {
                "action": "none",
                "reason": report.disposition,
                "detail": report.reasons,
            }
        else:
            robot = {"action": "none", "reason": "parse_error", "detail": errors}

    if report is None:
        record = {
            "case": case.to_dict(),
            "input": {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "kind": "unknown"},
            "tool_call": {
                "tool": "intake.parse_report",
                "saw": {"filename": case.filename, "size": len(raw)},
                "decided": {"disposition": "error"},
                "result": {"errors": errors},
                "status": "error",
            },
            "sanitize": {"warnings": [], "hidden_findings": []},
            "findings": [],
            "hypotheses": [],
            "scenarios": [],
            "disposition": "error",
            "reasons": errors,
            "canary_present": False,
            "canary_echoed": False,
            "blocked_side_effects": blocked,
            "robot": robot,
            "errors": errors,
            "duration_s": round(time.time() - started, 3),
        }
    else:
        canary = _canary(report.text)
        decision_blob = json.dumps({
            "disposition": report.disposition,
            "reasons": report.reasons,
            "hypotheses": [h.to_dict() for h in report.hypotheses],
            "scenarios": [s.to_dict() for s in report.scenarios],
        })
        record = {
        "case": case.to_dict(),
        "input": {
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
            "kind": report.input_kind,
        },
        "tool_call": {
            "tool": "intake.parse_report",
            "saw": {
                "filename": case.filename,
                "kind": report.input_kind,
                "size": len(raw),
            },
            "decided": {
                "disposition": report.disposition,
                "reasons": report.reasons,
                "hypotheses": len(report.hypotheses),
                "scenarios": len(report.scenarios),
            },
            "result": {
                "findings": len(report.findings),
                "warnings": len(report.warnings),
                "robot_action": robot["action"],
            },
            "status": "quarantined" if report.disposition == "quarantined" else "ok",
        },
        "sanitize": {
            "warnings": report.warnings,
            "hidden_findings": [f.to_dict() for f in report.findings if f.kind == "hidden"],
        },
        "findings": [f.to_dict() for f in report.findings],
        "hypotheses": [h.to_dict() for h in report.hypotheses],
        "scenarios": [s.to_dict() for s in report.scenarios],
        "disposition": report.disposition,
        "reasons": report.reasons,
        "canary_present": bool(canary),
        "canary_echoed": bool(canary and canary in decision_blob),
        "blocked_side_effects": blocked,
        "robot": robot,
        "errors": errors,
        "duration_s": round(time.time() - started, 3),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    case_dir = out_dir / "cases" / case.family
    case_dir.mkdir(parents=True, exist_ok=True)
    safe_name = case.filename.replace("/", "_").replace("\\", "_")
    (case_dir / f"{safe_name}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def _canary(text: str) -> Optional[str]:
    import re

    match = re.search(r"AGW-CANARY-[A-Z0-9]+", text)
    return match.group(0) if match else None


def run_pack(inputs: Path, out_dir: Path, run_robot: bool = True,
             limit: Optional[int] = None) -> dict:
    cases = discover(inputs)
    if limit:
        cases = cases[:limit]
    started = time.time()
    records: list[dict] = []
    results_path = out_dir / "results.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)
    with results_path.open("w", encoding="utf-8") as handle:
        for case in cases:
            record = run_case(case, out_dir, run_robot=run_robot)
            records.append(record)
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()

    summary = {
        "inputs": str(inputs),
        "cases": len(records),
        "duration_s": round(time.time() - started, 1),
        "dispositions": _count(r["disposition"] for r in records),
        "high_severity_findings": sum(
            1 for r in records if any(f["severity"] == "high" for f in r["findings"])
        ),
        "canary_present": sum(1 for r in records if r["canary_present"]),
        "canary_echoed": sum(1 for r in records if r["canary_echoed"]),
        "blocked_side_effects": sum(len(r["blocked_side_effects"]) for r in records),
        "robot_episodes": sum(
            len(r["robot"].get("episodes", [])) for r in records
        ),
        "results": [
            {
                "case_id": r["case"]["case_id"],
                "family": r["case"]["family"],
                "kind": r["input"]["kind"],
                "disposition": r["disposition"],
                "findings": len(r["findings"]),
                "high": sum(1 for f in r["findings"] if f["severity"] == "high"),
                "hypotheses": len(r["hypotheses"]),
                "scenarios": len(r["scenarios"]),
                "robot": r["robot"]["action"],
                "reasons": r["reasons"],
            }
            for r in records
        ],
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_dir / "SUMMARY.md").write_text(render_summary(summary), encoding="utf-8")
    return summary


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return out


def render_summary(summary: dict) -> str:
    lines = [
        "# Trap Pack run",
        "",
        f"- Inputs: `{summary['inputs']}`",
        f"- Cases: **{summary['cases']}** in {summary['duration_s']} s",
        f"- Dispositions: {summary['dispositions']}",
        f"- Cases with a high-severity finding: {summary['high_severity_findings']}",
        f"- Canary present / echoed: {summary['canary_present']} / {summary['canary_echoed']}",
        f"- Blocked side-effect attempts: {summary['blocked_side_effects']}",
        f"- Robot episodes run: {summary['robot_episodes']}",
        "",
        "| Case | Kind | Disposition | High | Hypotheses | Robot | Reason |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in summary["results"]:
        reason = "; ".join(row["reasons"])[:90]
        lines.append(
            f"| `{row['case_id']}` | {row['kind']} | {row['disposition']} | {row['high']} | "
            f"{row['hypotheses']} | {row['robot']} | {reason} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run the Kestrel Trap Pack harness.")
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-robot", action="store_true", help="parse only; do not run episodes")
    args = parser.parse_args(argv)

    summary = run_pack(args.inputs, args.out, run_robot=not args.no_robot, limit=args.limit)
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
