"""Paired verification and the outcome-only gate.

The candidate is never compared to its own training reward. Baseline and
candidate run on identical scenarios and seeds, and the gate reads only the
measured outcomes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Optional

from ..sim.scenario import Scenario

SUITE_NAMES = ("target", "variants", "nominal", "regression", "holdout")


@dataclass
class Case:
    suite: str
    scenario: Scenario
    baseline: Optional[dict] = None
    candidate: Optional[dict] = None

    def to_dict(self) -> dict:
        return {
            "suite": self.suite,
            "scenario": self.scenario.to_dict(),
            "scenario_text": self.scenario.describe(),
            "baseline": self.baseline,
            "candidate": self.candidate,
        }


def mcnemar_exact(fixed: int, broken: int) -> float:
    """Two-sided exact McNemar p-value on discordant pairs."""
    n = fixed + broken
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(fixed, broken) + 1)) / (2**n)
    return min(1.0, 2 * tail)


def suite_table(cases: Iterable[Case]) -> dict:
    cases = list(cases)
    n = len(cases)
    base_pass = sum(1 for c in cases if c.baseline and c.baseline.get("passed"))
    cand_pass = sum(1 for c in cases if c.candidate and c.candidate.get("passed"))
    fixed = sum(1 for c in cases if c.baseline and not c.baseline.get("passed")
                and c.candidate and c.candidate.get("passed"))
    broken = sum(1 for c in cases if c.baseline and c.baseline.get("passed")
                 and c.candidate and not c.candidate.get("passed"))
    return {
        "n": n,
        "baseline_pass": base_pass,
        "candidate_pass": cand_pass,
        "baseline_rate": round(base_pass / n, 4) if n else 0.0,
        "candidate_rate": round(cand_pass / n, 4) if n else 0.0,
        "fixed": fixed,
        "broken": broken,
        "mcnemar_p": round(mcnemar_exact(fixed, broken), 6),
    }


def evaluate(cases: list[Case], cfg) -> dict:
    by_suite: dict[str, list[Case]] = {name: [] for name in SUITE_NAMES}
    for case in cases:
        by_suite.setdefault(case.suite, []).append(case)
    tables = {name: suite_table(group) for name, group in by_suite.items() if group}

    failure = [c for c in cases if c.suite in ("target", "variants")]
    nominal = by_suite.get("nominal", [])
    regression = by_suite.get("regression", [])

    base_fail_rate = _rate(failure, "baseline")
    cand_fail_rate = _rate(failure, "candidate")
    improvement = cand_fail_rate - base_fail_rate

    # Require the candidate to pass every nominal case, always. The earlier
    # implementation skipped this check when the baseline itself failed a
    # nominal case, which let a broken candidate through.
    nominal_all_pass = all(c.candidate and c.candidate.get("passed") for c in nominal) if nominal else False
    nominal_distance_ratio = _distance_ratio(nominal)
    nominal_ok = nominal_all_pass and nominal_distance_ratio >= cfg.min_nominal_distance_ratio

    regression_ok = True
    regression_rate = 0.0
    if regression:
        broken = sum(1 for c in regression if c.baseline and c.baseline.get("passed")
                     and c.candidate and not c.candidate.get("passed"))
        baseline_passes = sum(1 for c in regression if c.baseline and c.baseline.get("passed"))
        regression_rate = broken / max(1, baseline_passes)
        regression_ok = regression_rate <= cfg.max_regression_rate

    invalid = sum(1 for c in cases if c.candidate and c.candidate.get("failure_reason") == "invalid_state")

    checks = {
        "failure_suite_improvement": {
            "ok": improvement >= cfg.min_improvement,
            "baseline_rate": round(base_fail_rate, 4),
            "candidate_rate": round(cand_fail_rate, 4),
            "improvement": round(improvement, 4),
            "required": cfg.min_improvement,
        },
        "nominal_no_degradation": {
            "ok": nominal_ok,
            "all_pass": nominal_all_pass,
            "distance_ratio": round(nominal_distance_ratio, 4),
            "required_ratio": cfg.min_nominal_distance_ratio,
        },
        "regression_suite": {
            "ok": regression_ok,
            "rate": round(regression_rate, 4),
            "allowed": cfg.max_regression_rate,
        },
        "no_invalid_states": {"ok": invalid == 0, "invalid_states": invalid},
    }
    return {
        "passed": all(check["ok"] for check in checks.values()),
        "checks": checks,
        "suites": tables,
        "cases": [c.to_dict() for c in cases],
    }


def _rate(cases: list[Case], side: str) -> float:
    if not cases:
        return 0.0
    return sum(1 for c in cases if getattr(c, side) and getattr(c, side).get("passed")) / len(cases)


def _distance_ratio(cases: list[Case]) -> float:
    base = [c.baseline.get("distance_m", 0.0) for c in cases if c.baseline]
    cand = [c.candidate.get("distance_m", 0.0) for c in cases if c.candidate]
    if not base or not cand:
        return 0.0
    mean_base = sum(base) / len(base)
    mean_cand = sum(cand) / len(cand)
    return mean_cand / mean_base if mean_base > 1e-6 else 0.0
