"""Gymnasium environment: 12-D residual added to the CPG targets.

A zero action reproduces the baseline controller exactly, so the learned
policy starts from the behaviour it is supposed to improve.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Optional

import gymnasium as gym
import mujoco
import numpy as np

from .gait import TrotCPG
from .metrics import EpisodeMonitor
from .robot import FRAME_SKIP, NU, build_model, joint_limits, nominal_pose
from .scenario import Push, Scenario

RESIDUAL_SCALE = 0.3
RESIDUAL_PER_JOINT = np.array([0.5, 0.35, 0.35] * 4)
TARGET_SPEED = 0.4
OBS_DIM = 48
RECORD_EVERY = 2


class KestrelEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, scenario: Optional[Scenario] = None,
                 scenario_sampler: Optional[Callable[[np.random.Generator], Scenario]] = None,
                 record: bool = False, terminate_on_fall: bool = True,
                 post_fall_s: float = 1.0,
                 abort_flag: Optional[Callable[[], bool]] = None,
                 residual_penalty: float = 0.02):
        super().__init__()
        self.fixed_scenario = scenario
        self.sampler = scenario_sampler
        self.record = record
        self.terminate_on_fall = terminate_on_fall
        self.post_fall_s = post_fall_s
        self.abort_flag = abort_flag
        self.residual_penalty = residual_penalty
        self.cpg = TrotCPG()
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
        self.action_space = gym.spaces.Box(-1.0, 1.0, (NU,), np.float32)
        self.q_lo, self.q_hi = joint_limits()
        self.q_nom = nominal_pose()
        self.model: Optional[mujoco.MjModel] = None
        self.data: Optional[mujoco.MjData] = None
        self.scenario = Scenario()
        self.live_force = np.zeros(3)
        self.live_until = -1.0
        self.prev_action = np.zeros(NU)
        self.steps = 0
        self.fall_time: Optional[float] = None
        self.torso = 0
        self.torso_geom = 0
        self.foot_geoms: list[int] = []
        self.monitor: Optional[EpisodeMonitor] = None

    def reset(self, *, seed: Optional[int] = None, options: Optional[dict[str, Any]] = None):
        super().reset(seed=seed)
        options = options or {}
        if options.get("scenario") is not None:
            sc = options["scenario"]
        elif self.fixed_scenario is not None:
            sc = self.fixed_scenario
        elif self.sampler is not None:
            sc = self.sampler(self.np_random)
        else:
            sc = Scenario()
        sc.validate()
        self.scenario = sc
        self.model = build_model(sc)
        self.data = mujoco.MjData(self.model)
        m, d = self.model, self.data

        self.torso = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "torso")
        self.torso_geom = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "torso")
        self.foot_geoms = [
            mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, f"{leg}_foot")
            for leg in ("FL", "FR", "RL", "RR")
        ]

        rng = np.random.default_rng(sc.seed)
        d.qpos[2] = 0.33
        d.qpos[7:] = self.q_nom + rng.normal(0, 0.03, NU)
        yaw = rng.normal(0, 0.03)
        d.qpos[3:7] = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        d.ctrl[:] = d.qpos[7:]
        mujoco.mj_forward(m, d)

        self.prev_action = np.zeros(NU)
        self.live_until = -1.0
        self.steps = 0
        self.fall_time = None
        self.monitor = EpisodeMonitor(sc, float(d.qpos[0]), record=self.record, model=m)
        self.monitor.observe(m, d, self._push_force(), self.torso, self.torso_geom,
                             self.foot_geoms, np.zeros(NU), force=True)
        return self._obs(), {"scenario": sc.to_dict()}

    def apply_live_push(self, magnitude_n: float, direction_deg: float, duration_s: float = 0.15) -> None:
        Push(magnitude_n, direction_deg, 0.5, duration_s).validate()
        angle = math.radians(direction_deg)
        self.live_force = np.array([magnitude_n * math.cos(angle), magnitude_n * math.sin(angle), 0.0])
        self.live_until = self.data.time + duration_s

    def _push_force(self) -> np.ndarray:
        force = np.zeros(3)
        t = self.data.time
        if t < self.live_until:
            force += self.live_force
        for push in self.scenario.pushes:
            if push.start_s <= t < push.start_s + push.duration_s:
                angle = math.radians(push.direction_deg)
                force[0] += push.magnitude_n * math.cos(angle)
                force[1] += push.magnitude_n * math.sin(angle)
        return force

    def _obs(self) -> np.ndarray:
        d = self.data
        rotation = d.xmat[self.torso].reshape(3, 3)
        gravity = rotation.T @ np.array([0.0, 0.0, -1.0])
        phase = self.cpg.phase(d.time)
        obs = np.concatenate([
            gravity,
            0.25 * d.qvel[3:6],
            rotation.T @ d.qvel[0:3],
            [d.qpos[2] - 0.3],
            d.qpos[7:] - self.q_nom,
            0.05 * d.qvel[6:],
            [math.sin(phase), math.cos(phase)],
            self.prev_action,
        ])
        return np.clip(obs, -10, 10).astype(np.float32)

    def step(self, action):
        m, d = self.model, self.data
        a = np.clip(np.asarray(action, dtype=np.float64).reshape(NU), -1.0, 1.0)
        target = self.cpg.targets(d.time) + RESIDUAL_PER_JOINT * a
        d.ctrl[:] = np.clip(target, self.q_lo, self.q_hi)

        for _ in range(FRAME_SKIP):
            d.xfrc_applied[self.torso, :3] = self._push_force()
            mujoco.mj_step(m, d)
        d.xfrc_applied[self.torso, :3] = 0.0

        if not np.all(np.isfinite(d.qpos)):
            self.monitor.invalid_state = True
            return np.zeros(OBS_DIM, np.float32), -10.0, True, False, {"invalid_state": True}

        self.steps += 1
        fell = self.monitor.observe(
            m, d, self._push_force(), self.torso, self.torso_geom, self.foot_geoms, a,
            force=(self.steps % RECORD_EVERY == 0),
        )

        up = d.xmat[self.torso][8]
        vx, vy = d.qvel[0], d.qvel[1]
        reward = (
            0.6 * float(np.clip(vx / TARGET_SPEED, -1.0, 1.0))
            + 1.0 * up
            + 0.6
            - 0.4 * abs(vy)
            - 0.08 * float(np.sum(d.qvel[3:5] ** 2))
            - self.residual_penalty * float(np.sum(a**2))
            - 0.05 * float(np.sum((a - self.prev_action) ** 2))
        )
        self.prev_action = a

        terminated = False
        if fell and self.fall_time is None:
            self.fall_time = d.time
            reward -= 30.0
            if self.terminate_on_fall:
                terminated = True
        if self.fall_time is not None and not self.terminate_on_fall and d.time - self.fall_time >= self.post_fall_s:
            terminated = True

        truncated = d.time >= self.scenario.duration_s - 1e-9
        if self.abort_flag is not None and self.abort_flag():
            truncated = True
            self.monitor.aborted = True
        return self._obs(), reward, terminated, truncated, {}

    def summary(self) -> dict:
        return self.monitor.summary(self.data)
