"""Guardrails enforced in code: budgets, hard caps, the kill switch, path confinement.

Nothing here depends on a prompt. A run config can ask for less than a cap,
never more, and the kill switch is checked before every unit of work.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator

from .. import config
from ..store import get_control, log_event, set_control

# Absolute ceilings. A run may request less, never more.
HARD_CAPS: dict[str, int] = {
    "max_experiments": 400,
    "max_training_timesteps": 2_000_000,
    "max_training_wall_s": 3600,
    "max_training_attempts": 3,
    "max_run_wall_s": 3 * 3600,
    "max_experiment_retries": 3,
    "max_experiment_wall_s": 60,
    "max_n_envs": 12,
}


class RunConfig(BaseModel):
    """Budgets and safety limits for one autonomous run, validated before it starts."""

    mode: str = Field("autopilot", pattern="^(autopilot|break)$")
    max_experiments: int = Field(60, ge=4, le=HARD_CAPS["max_experiments"])
    training_timesteps: int = Field(400_000, ge=2_000, le=HARD_CAPS["max_training_timesteps"])
    max_training_wall_s: int = Field(900, ge=10, le=HARD_CAPS["max_training_wall_s"])
    max_training_attempts: int = Field(2, ge=1, le=HARD_CAPS["max_training_attempts"])
    max_run_wall_s: int = Field(3600, ge=60, le=HARD_CAPS["max_run_wall_s"])
    max_experiment_retries: int = Field(2, ge=0, le=HARD_CAPS["max_experiment_retries"])
    max_experiment_wall_s: int = Field(30, ge=2, le=HARD_CAPS["max_experiment_wall_s"])
    max_verification_runs: int = Field(160, ge=10, le=400)
    n_envs: int = Field(8, ge=1, le=HARD_CAPS["max_n_envs"])
    seed: int = 0

    min_improvement: float = Field(0.25, ge=0.0, le=1.0)
    max_regression_rate: float = Field(0.10, ge=0.0, le=1.0)
    min_nominal_distance_ratio: float = Field(0.85, ge=0.0, le=1.5)
    verification_seeds: int = Field(2, ge=1, le=5)
    holdout_scenarios: int = Field(12, ge=0, le=60)
    record_traces: bool = True

    lines: Optional[list[str]] = Field(None, max_length=10)
    focus: list[dict] = Field(default_factory=list, max_length=12)
    incident_id: Optional[str] = Field(None, max_length=80)

    chaos_rate: float = Field(0.0, ge=0.0, le=0.5)
    profile: str = Field("default", pattern="^(default|demo|quick|custom)$")
    trigger: str = Field("manual", pattern="^(manual|schedule|incident|cli|api)$")

    @model_validator(mode="after")
    def _check_totals(self):
        if self.training_timesteps * self.max_training_attempts > HARD_CAPS["max_training_timesteps"] * 2:
            raise ValueError("total training budget exceeds the hard cap")
        return self


PROFILES: dict[str, dict] = {
    "quick": {
        "max_experiments": 16,
        "training_timesteps": 12_000,
        "max_training_wall_s": 240,
        "max_training_attempts": 2,
        "max_run_wall_s": 900,
        "n_envs": 4,
        "verification_seeds": 1,
        "holdout_scenarios": 6,
    },
    "demo": {
        "max_experiments": 24,
        "training_timesteps": 30_000,
        "max_training_wall_s": 420,
        "max_training_attempts": 2,
        "max_run_wall_s": 1500,
        "n_envs": 6,
        "verification_seeds": 1,
        "holdout_scenarios": 8,
    },
    "default": {},
}


def profile_config(name: str) -> dict:
    if name not in PROFILES:
        raise ValueError(f"unknown profile {name!r}; expected one of {sorted(PROFILES)}")
    return dict(PROFILES[name])


class KillSwitchEngaged(RuntimeError):
    """Raised when work is attempted while the kill switch is engaged."""


class BudgetExceeded(RuntimeError):
    """Raised when a run exhausts an experiment, time, or training budget."""


def kill_state() -> dict:
    return get_control("kill_switch", {"engaged": False})


def kill_engaged() -> bool:
    return bool(kill_state().get("engaged"))


def engage_kill(triggered_by: str, reason: str) -> dict:
    state = {"engaged": True, "triggered_by": triggered_by, "reason": reason, "at": time.time()}
    set_control("kill_switch", state)
    config.ensure_dirs()
    config.KILL_FLAG.write_text(f"{triggered_by}: {reason}", encoding="utf-8")
    log_event(None, "kill_switch_engaged", f"Kill switch engaged by {triggered_by}: {reason}",
              level="warning", data=state)
    return state


def reset_kill(triggered_by: str) -> dict:
    state = {"engaged": False, "reset_by": triggered_by, "at": time.time()}
    set_control("kill_switch", state)
    if config.KILL_FLAG.exists():
        config.KILL_FLAG.unlink()
    log_event(None, "kill_switch_reset", f"Kill switch reset by {triggered_by}", level="warning", data=state)
    return state


def ensure_not_killed() -> None:
    if kill_engaged():
        raise KillSwitchEngaged("kill switch is engaged; reset it explicitly before starting new work")


def kill_flag_path() -> Path:
    config.ensure_dirs()
    return config.KILL_FLAG


def safe_path(path: Path | str) -> Path:
    """Resolve a path and refuse anything outside the artifact directories."""
    resolved = Path(path).resolve()
    for root in config.ALLOWED_WRITE_ROOTS:
        try:
            resolved.relative_to(root.resolve())
            return resolved
        except ValueError:
            continue
    raise PermissionError(f"refusing to touch {resolved}: outside the artifact directories")


def confine(path: Path | str, root: Path) -> Path:
    """Resolve a path and require it to be inside one specific directory (reads)."""
    resolved = Path(path).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise PermissionError(f"refusing to read {resolved}: outside {root}") from exc
    return resolved


class Budget:
    """Consumption against a RunConfig. Raises before work that would exceed a cap."""

    def __init__(self, cfg: RunConfig, started_at: Optional[float] = None,
                 experiments_used: int = 0, training_steps_used: int = 0,
                 training_attempts_used: int = 0):
        self.cfg = cfg
        self.started_at = started_at if started_at is not None else time.time()
        self.experiments_used = experiments_used
        self.training_steps_used = training_steps_used
        self.training_attempts_used = training_attempts_used

    def experiments_left(self) -> int:
        return self.cfg.max_experiments - self.experiments_used

    def charge_experiment(self) -> None:
        if self.experiments_used >= self.cfg.max_experiments:
            raise BudgetExceeded(f"experiment budget exhausted ({self.cfg.max_experiments})")
        self.experiments_used += 1

    def check_wall(self) -> None:
        elapsed = time.time() - self.started_at
        if elapsed > self.cfg.max_run_wall_s:
            raise BudgetExceeded(f"run wall-clock budget exceeded ({self.cfg.max_run_wall_s}s)")

    def can_train(self) -> bool:
        return self.training_attempts_used < self.cfg.max_training_attempts

    def snapshot(self) -> dict[str, Any]:
        return {
            "experiments_used": self.experiments_used,
            "max_experiments": self.cfg.max_experiments,
            "training_steps_used": self.training_steps_used,
            "max_training_steps": self.cfg.training_timesteps * self.cfg.max_training_attempts,
            "training_attempts_used": self.training_attempts_used,
            "max_training_attempts": self.cfg.max_training_attempts,
            "wall_s": round(time.time() - self.started_at, 1),
            "max_run_wall_s": self.cfg.max_run_wall_s,
        }
