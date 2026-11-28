"""Load a trained residual policy for verification and replay."""
from __future__ import annotations

from pathlib import Path

import numpy as np


class ResidualPolicy:
    """Wraps a Stable-Baselines3 PPO model as a deterministic policy."""

    def __init__(self, model_path: Path, name: str):
        from stable_baselines3 import PPO

        self.model = PPO.load(str(model_path), device="cpu")
        self.name = name

    def act(self, obs: np.ndarray) -> np.ndarray:
        action, _ = self.model.predict(obs, deterministic=True)
        return np.asarray(action, dtype=np.float32).reshape(12)
