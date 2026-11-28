"""Central pattern generator: the baseline trot controller.

Diagonal pairs move in anti-phase. The baseline is open loop with respect to
body attitude, which is the weakness the agent is built to find.
"""
from __future__ import annotations

import math

import numpy as np

from .robot import LEGS, STAND_HIP, STAND_KNEE

PHASE_OFFSET = {"FL": 0.0, "RR": 0.0, "FR": math.pi, "RL": math.pi}


class TrotCPG:
    def __init__(self, freq_hz: float = 2.0, hip_amp: float = 0.26,
                 knee_amp: float = 0.55, ramp_s: float = 0.6, start_s: float = 0.3):
        self.freq = freq_hz
        self.hip_amp = hip_amp
        self.knee_amp = knee_amp
        self.ramp_s = ramp_s
        self.start_s = start_s

    def params(self) -> dict:
        return {
            "freq_hz": self.freq,
            "hip_amp": self.hip_amp,
            "knee_amp": self.knee_amp,
            "ramp_s": self.ramp_s,
            "start_s": self.start_s,
            "stand_hip": STAND_HIP,
            "stand_knee": STAND_KNEE,
        }

    def phase(self, t: float) -> float:
        return 2 * math.pi * self.freq * max(0.0, t - self.start_s)

    def targets(self, t: float) -> np.ndarray:
        ramp = float(np.clip((t - self.start_s) / self.ramp_s, 0.0, 1.0))
        base = self.phase(t)
        q: list[float] = []
        for leg in LEGS:
            phase = base + PHASE_OFFSET[leg]
            hip = STAND_HIP + ramp * self.hip_amp * math.cos(phase)
            knee = STAND_KNEE - ramp * self.knee_amp * max(0.0, math.sin(phase))
            q += [0.0, hip, knee]
        return np.array(q)
