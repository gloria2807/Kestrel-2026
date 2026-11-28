"""Run a single episode with any policy and return measured metrics.

A policy is anything with ``act(obs) -> np.ndarray``. The baseline policy is
``ZeroPolicy``, which adds no residual, so the baseline is exactly the CPG.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Protocol

import numpy as np

from .env import KestrelEnv
from .scenario import Scenario


class Policy(Protocol):
    name: str

    def act(self, obs: np.ndarray) -> np.ndarray: ...


class ZeroPolicy:
    """The immutable baseline: no residual, pure open-loop trot."""

    name = "baseline-cpg-v1"

    def act(self, obs: np.ndarray) -> np.ndarray:
        return np.zeros(12, dtype=np.float32)


@dataclass
class EpisodeResult:
    scenario: Scenario
    policy: str
    metrics: dict
    frames: list[list[float]]
    telemetry: list[dict]

    def to_dict(self, include_frames: bool = True) -> dict:
        out = {
            "scenario": self.scenario.to_dict(),
            "scenario_key": self.scenario.key(),
            "scenario_text": self.scenario.describe(),
            "policy": self.policy,
            "metrics": self.metrics,
            "telemetry": self.telemetry,
        }
        if include_frames:
            out["frames"] = self.frames
        return out


def run_episode(scenario: Scenario, policy: Policy, record: bool = True,
                abort_flag: Optional[Callable[[], bool]] = None) -> EpisodeResult:
    scenario.validate()
    env = KestrelEnv(scenario=scenario, record=record, abort_flag=abort_flag)
    try:
        obs, _ = env.reset(seed=scenario.seed)
        done = False
        while not done:
            action = policy.act(obs)
            obs, _reward, terminated, truncated, _info = env.step(action)
            done = terminated or truncated
        metrics = env.summary()
        return EpisodeResult(
            scenario=scenario,
            policy=getattr(policy, "name", "policy"),
            metrics=metrics,
            frames=env.monitor.frames,
            telemetry=env.monitor.telemetry,
        )
    finally:
        env.close()
