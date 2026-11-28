"""The scenario contract shared by search, training, verification and intake.

A scenario is a small, fully validated description of one physics experiment.
Every value is checked against ``LIMITS`` before it reaches MuJoCo. Out-of-range
input is rejected with a reason; it is never silently clamped.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Optional

LIMITS: dict[str, tuple[float, float]] = {
    "push_magnitude_n": (0.0, 450.0),
    "push_duration_s": (0.02, 0.5),
    "push_start_s": (0.5, 7.0),
    "push_impulse_ns": (0.0, 90.0),
    "friction": (0.05, 2.0),
    "terrain_roughness_m": (0.0, 0.08),
    "obstacle_height_m": (0.0, 0.15),
    "obstacle_x_m": (0.4, 3.0),
    "payload_kg": (0.0, 10.0),
    "payload_offset_m": (-0.2, 0.2),
    "motor_strength": (0.3, 1.3),
    "duration_s": (1.0, 15.0),
}
MAX_PUSHES = 3


class ScenarioValidationError(ValueError):
    """A scenario cannot be simulated as written."""


@dataclass
class Push:
    magnitude_n: float
    direction_deg: float
    start_s: float = 2.0
    duration_s: float = 0.15

    def validate(self) -> None:
        _check("push_magnitude_n", self.magnitude_n)
        _check("push_start_s", self.start_s)
        _check("push_duration_s", self.duration_s)
        if not math.isfinite(self.direction_deg):
            raise ScenarioValidationError("push direction must be finite")
        impulse = abs(self.magnitude_n) * self.duration_s
        _check("push_impulse_ns", impulse, label="push impulse")

    def describe(self) -> str:
        return f"push {self.magnitude_n:.0f}N@{self.direction_deg:.0f}deg t={self.start_s:.2f}s/{self.duration_s:.2f}s"

    def to_dict(self) -> dict[str, float]:
        return {
            "magnitude_n": self.magnitude_n,
            "direction_deg": self.direction_deg,
            "start_s": self.start_s,
            "duration_s": self.duration_s,
        }


@dataclass
class Scenario:
    seed: int = 0
    label: str = "nominal"
    pushes: list[Push] = field(default_factory=list)
    friction: float = 1.0
    terrain_roughness_m: float = 0.0
    obstacle_height_m: float = 0.0
    obstacle_x_m: float = 1.2
    payload_kg: float = 0.0
    payload_offset_m: float = 0.0
    motor_strength: float = 1.0
    duration_s: float = 8.0

    def validate(self) -> bool:
        if not isinstance(self.seed, int):
            raise ScenarioValidationError("seed must be an integer")
        if len(self.pushes) > MAX_PUSHES:
            raise ScenarioValidationError(f"at most {MAX_PUSHES} pushes per episode")
        for push in self.pushes:
            push.validate()
        _check("friction", self.friction)
        _check("terrain_roughness_m", self.terrain_roughness_m)
        _check("obstacle_height_m", self.obstacle_height_m)
        _check("obstacle_x_m", self.obstacle_x_m)
        _check("payload_kg", self.payload_kg)
        _check("payload_offset_m", self.payload_offset_m)
        _check("motor_strength", self.motor_strength)
        _check("duration_s", self.duration_s)
        return True

    def key(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def families(self) -> list[str]:
        families: list[str] = []
        if self.pushes:
            families.append("push")
        if self.friction < 0.95:
            families.append("slippery")
        if self.terrain_roughness_m > 0.0:
            families.append("rough_terrain")
        if self.obstacle_height_m > 0.0:
            families.append("obstacle")
        if self.payload_kg > 0.0:
            families.append("payload")
        if self.motor_strength < 0.99:
            families.append("motor_weakness")
        return families or ["nominal"]

    def describe(self) -> str:
        parts: list[str] = [p.describe() for p in self.pushes]
        if self.friction < 0.95:
            parts.append(f"friction {self.friction:.2f}")
        if self.terrain_roughness_m > 0.0:
            parts.append(f"terrain +/-{self.terrain_roughness_m * 100:.1f}cm")
        if self.obstacle_height_m > 0.0:
            parts.append(f"step {self.obstacle_height_m * 100:.1f}cm@x={self.obstacle_x_m:.1f}m")
        if self.payload_kg > 0.0:
            parts.append(f"payload {self.payload_kg:.1f}kg@{self.payload_offset_m:+.2f}m")
        if self.motor_strength < 0.99:
            parts.append(f"motors {self.motor_strength * 100:.0f}%")
        return " + ".join(parts) if parts else "nominal"

    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "label": self.label,
            "pushes": [p.to_dict() for p in self.pushes],
            "friction": self.friction,
            "terrain_roughness_m": self.terrain_roughness_m,
            "obstacle_height_m": self.obstacle_height_m,
            "obstacle_x_m": self.obstacle_x_m,
            "payload_kg": self.payload_kg,
            "payload_offset_m": self.payload_offset_m,
            "motor_strength": self.motor_strength,
            "duration_s": self.duration_s,
        }

    @classmethod
    def from_dict(cls, data: Optional[dict[str, Any]]) -> "Scenario":
        data = dict(data or {})
        pushes = [Push(**p) if isinstance(p, dict) else p for p in data.pop("pushes", [])]
        allowed = {f for f in cls.__dataclass_fields__ if f != "pushes"}
        unknown = set(data) - allowed
        if unknown:
            raise ScenarioValidationError(f"unknown scenario fields: {sorted(unknown)}")
        scenario = cls(pushes=pushes, **data)
        scenario.validate()
        return scenario


def _check(name: str, value: float, label: Optional[str] = None) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
        raise ScenarioValidationError(f"{label or name} must be a finite number")
    low, high = LIMITS[name]
    if not (low - 1e-9 <= float(value) <= high + 1e-9):
        raise ScenarioValidationError(f"{label or name}={value} outside [{low}, {high}]")
