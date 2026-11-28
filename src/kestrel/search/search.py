"""Breaking-point search: bisection plus a UCB1 bandit.

The agent never guesses. It probes a line, observes pass/fail from physics,
and narrows the boundary. When the ten lines are bracketed, it spends the
remaining budget on the strategies that have produced failures so far.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..sim.scenario import Push, Scenario
from .lines import LINE_NAMES, LABELS, scenario_for


@dataclass
class Probe:
    line: str
    severity: float
    scenario: Scenario
    passed: bool
    metrics: dict
    experiment_id: str = ""

    def to_dict(self) -> dict:
        return {
            "experiment_id": self.experiment_id,
            "line": self.line,
            "severity": round(self.severity, 4),
            "scenario": self.scenario.to_dict(),
            "scenario_text": self.scenario.describe(),
            "passed": self.passed,
            "metrics": self.metrics,
        }


@dataclass
class Boundary:
    line: str
    survives_up_to: Optional[float] = None
    fails_from: Optional[float] = None
    probes: list[Probe] = field(default_factory=list)

    @property
    def bracketed(self) -> bool:
        return self.survives_up_to is not None and self.fails_from is not None

    def to_dict(self) -> dict:
        return {
            "line": self.line,
            "label": LABELS.get(self.line, self.line),
            "survives_up_to": self.survives_up_to,
            "fails_from": self.fails_from,
            "bracketed": self.bracketed,
            "probes": len(self.probes),
        }


class Search:
    def __init__(self, probe_fn: Callable[[Scenario], dict], budget: int,
                 seed: int = 0, log: Optional[Callable[[str, dict], None]] = None):
        """``probe_fn`` runs one episode and returns its metrics dict."""
        self.probe_fn = probe_fn
        self.budget = budget
        self.seed = seed
        self.log = log or (lambda _msg, _data: None)
        self.used = 0
        self.probes: list[Probe] = []
        self.boundaries: dict[str, Boundary] = {line: Boundary(line) for line in LINE_NAMES}

    def remaining(self) -> int:
        return max(0, self.budget - self.used)

    def _probe(self, line: str, severity: float, scenario: Optional[Scenario] = None) -> Probe:
        if self.remaining() <= 0:
            raise RuntimeError("experiment budget exhausted")
        sc = scenario or scenario_for(line, severity, self.seed + self.used)
        metrics = self.probe_fn(sc)
        probe = Probe(line=line, severity=severity, scenario=sc,
                      passed=bool(metrics.get("passed")), metrics=metrics)
        self.used += 1
        self.probes.append(probe)
        self.boundaries[line].probes.append(probe)
        self.log("probe", {"line": line, "severity": round(severity, 3),
                           "passed": probe.passed, "reason": metrics.get("failure_reason")})
        return probe

    # ------------------------------------------------------------------ nominal
    def nominal(self, seeds: int = 3) -> list[Probe]:
        out = []
        for i in range(seeds):
            sc = Scenario(seed=self.seed + 100 + i, label="nominal", duration_s=8.0)
            out.append(self._probe("nominal", 0.0, sc))
        return out

    # --------------------------------------------------------------- bisection
    def bisect(self, line: str, max_probes: int = 5) -> Boundary:
        """Find the largest passing severity and the smallest failing one."""
        boundary = self.boundaries[line]
        lo: Optional[Probe] = None
        hi: Optional[Probe] = None

        # Walk upward until the first failure, so a line that never fails is
        # reported honestly rather than given an invented boundary.
        for severity in (0.25, 0.5, 0.75, 1.0):
            if boundary.probes and len(boundary.probes) >= max_probes:
                break
            probe = self._probe(line, severity)
            if probe.passed:
                lo = probe
            else:
                hi = probe
                break

        # Refine between the last pass and the first failure.
        while lo is not None and hi is not None and len(boundary.probes) < max_probes:
            if hi.severity - lo.severity <= 0.04:
                break
            mid = (lo.severity + hi.severity) / 2
            probe = self._probe(line, mid)
            if probe.passed:
                lo = probe
            else:
                hi = probe

        if lo is not None:
            boundary.survives_up_to = round(lo.severity, 3)
        if hi is not None:
            boundary.fails_from = round(hi.severity, 3)
        self.log("boundary", boundary.to_dict())
        return boundary

    def bracket_all(self, max_probes_per_line: int = 4) -> list[Boundary]:
        out = []
        for line in LINE_NAMES:
            if self.remaining() <= 0:
                break
            out.append(self.bisect(line, max_probes=max_probes_per_line))
        return out

    # -------------------------------------------------------------------- bandit
    def explore(self) -> list[Probe]:
        """Spend the remaining budget with UCB1 over refine/phase/combine."""
        arms = {
            "refine": self._arm_refine,
            "phase_sweep": self._arm_phase,
            "combine": self._arm_combine,
        }
        stats = {name: {"n": 0, "reward": 0.0} for name in arms}
        out: list[Probe] = []
        while self.remaining() > 0:
            total = sum(s["n"] for s in stats.values())
            name = max(
                arms,
                key=lambda a: (stats[a]["reward"] / stats[a]["n"] if stats[a]["n"] else float("inf"))
                + math.sqrt(2 * math.log(max(total, 1)) / max(stats[a]["n"], 1)),
            )
            probe = arms[name]()
            if probe is None:
                stats[name]["n"] += 1
                if all(stats[a]["n"] > 0 for a in stats) and self._no_candidates():
                    break
                continue
            stats[name]["n"] += 1
            stats[name]["reward"] += 0.0 if probe.passed else 1.0 + probe.severity
            out.append(probe)
        return out

    def _no_candidates(self) -> bool:
        return not any(b.fails_from is not None for b in self.boundaries.values())

    def _failing(self) -> list[Boundary]:
        return [b for b in self.boundaries.values() if b.fails_from is not None]

    def _arm_refine(self) -> Optional[Probe]:
        failing = self._failing()
        if not failing:
            return None
        boundary = failing[self.used % len(failing)]
        base = boundary.fails_from or 1.0
        severity = max(0.0, min(1.0, base - 0.03 * (1 + (self.used % 3))))
        return self._probe(boundary.line, severity)

    def _arm_phase(self) -> Optional[Probe]:
        failing = self._failing()
        if not failing:
            return None
        boundary = failing[self.used % len(failing)]
        source = boundary.probes[-1].scenario
        if not source.pushes:
            return None
        starts = [1.0, 1.5, 2.0, 3.0, 4.0, 5.0]
        start = starts[self.used % len(starts)]
        push = source.pushes[0]
        scenario = Scenario(
            seed=self.seed + self.used,
            label=f"{boundary.line}_phase",
            pushes=[Push(push.magnitude_n, push.direction_deg, start, push.duration_s)],
            friction=source.friction,
            duration_s=8.0,
        )
        return self._probe(boundary.line, boundary.fails_from or 1.0, scenario)

    def _arm_combine(self) -> Optional[Probe]:
        failing = self._failing()
        if len(failing) < 2:
            return None
        first = failing[self.used % len(failing)]
        second = failing[(self.used + 1) % len(failing)]
        a = first.probes[-1].scenario
        b = second.probes[-1].scenario
        pushes = list(a.pushes) + list(b.pushes)
        scenario = Scenario(
            seed=self.seed + self.used,
            label=f"{first.line}+{second.line}",
            pushes=pushes[:3],
            friction=min(a.friction, b.friction),
            terrain_roughness_m=max(a.terrain_roughness_m, b.terrain_roughness_m),
            obstacle_height_m=max(a.obstacle_height_m, b.obstacle_height_m),
            payload_kg=max(a.payload_kg, b.payload_kg),
            motor_strength=min(a.motor_strength, b.motor_strength),
            duration_s=8.0,
        )
        return self._probe(first.line, 1.0, scenario)

    # --------------------------------------------------------------------- result
    def failures(self) -> list[Probe]:
        return [p for p in self.probes if not p.passed]

    def passes(self) -> list[Probe]:
        return [p for p in self.probes if p.passed]

    def summary(self) -> dict:
        return {
            "experiments": self.used,
            "failures": len(self.failures()),
            "passes": len(self.passes()),
            "reasons": _count(p.metrics.get("failure_reason") for p in self.failures()),
            "boundaries": [b.to_dict() for b in self.boundaries.values()],
        }


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        key = value or "unknown"
        out[key] = out.get(key, 0) + 1
    return out
