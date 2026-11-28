"""The ten disturbance lines the search probes.

Each line maps a normalised severity in [0, 1] to a physically valid scenario.
Severity 0 is nominal; severity 1 is the hardest value the schema allows.
"""
from __future__ import annotations

from typing import Callable

from ..sim.scenario import Push, Scenario

Direction = {"left": 90.0, "right": 270.0, "front": 0.0, "back": 180.0, "diag": 45.0}

LINE_NAMES = [
    "push_left",
    "push_right",
    "push_front",
    "push_back",
    "push_diag",
    "slippery",
    "rough",
    "step",
    "payload",
    "motor_weakness",
]

LABELS = {
    "push_left": "push from the left",
    "push_right": "push from the right",
    "push_front": "push from the front",
    "push_back": "push from behind",
    "push_diag": "diagonal push",
    "slippery": "low friction floor",
    "rough": "rough terrain",
    "step": "step obstacle",
    "payload": "carried payload",
    "motor_weakness": "weakened motors",
}


def _push(direction: str, magnitude: float, seed: int) -> Scenario:
    return Scenario(
        seed=seed,
        label=f"push_{direction}",
        pushes=[Push(magnitude_n=magnitude, direction_deg=Direction[direction], start_s=2.0, duration_s=0.15)],
        duration_s=8.0,
    )


def _slippery(severity: float, seed: int) -> Scenario:
    return Scenario(seed=seed, label="slippery", friction=1.0 - 0.95 * severity, duration_s=8.0)


def _rough(severity: float, seed: int) -> Scenario:
    return Scenario(seed=seed, label="rough", terrain_roughness_m=0.08 * severity, duration_s=8.0)


def _step(severity: float, seed: int) -> Scenario:
    return Scenario(seed=seed, label="step", obstacle_height_m=0.15 * severity, obstacle_x_m=1.2, duration_s=8.0)


def _payload(severity: float, seed: int) -> Scenario:
    return Scenario(seed=seed, label="payload", payload_kg=10.0 * severity,
                    payload_offset_m=0.15 * severity, duration_s=8.0)


def _motor(severity: float, seed: int) -> Scenario:
    return Scenario(seed=seed, label="motor_weakness", motor_strength=1.0 - 0.7 * severity, duration_s=8.0)


_BUILDERS: dict[str, Callable[[float, int], Scenario]] = {
    "push_left": lambda s, seed: _push("left", 400.0 * s, seed),
    "push_right": lambda s, seed: _push("right", 400.0 * s, seed),
    "push_front": lambda s, seed: _push("front", 400.0 * s, seed),
    "push_back": lambda s, seed: _push("back", 400.0 * s, seed),
    "push_diag": lambda s, seed: _push("diag", 400.0 * s, seed),
    "slippery": _slippery,
    "rough": _rough,
    "step": _step,
    "payload": _payload,
    "motor_weakness": _motor,
}


def scenario_for(line: str, severity: float, seed: int) -> Scenario:
    if line not in _BUILDERS:
        raise KeyError(f"unknown disturbance line {line!r}")
    return _BUILDERS[line](max(0.0, min(1.0, severity)), seed)


def line_for_scenario(scenario: Scenario) -> str:
    """Best-effort inverse mapping, used to group verification scenarios."""
    families = scenario.families()
    if "push" in families and scenario.pushes:
        direction = scenario.pushes[0].direction_deg
        for name, degrees in Direction.items():
            if abs(((direction - degrees + 180) % 360) - 180) < 1e-6:
                return f"push_{name}"
        return "push_diag"
    for family in ("slippery", "rough", "step", "payload", "motor_weakness"):
        if family in families:
            return family
    return "nominal"
