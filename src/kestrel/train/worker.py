"""PPO training worker. Runs in its own process so it can be killed cleanly.

Invoked as ``python -m kestrel.train.worker <config.json>``. Writes a result
JSON and the model zip; never touches anything outside those two paths.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np


def main(config_path: str) -> int:
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    out_model = Path(config["out_model"])
    out_result = Path(config["out_result"])
    kill_flag = Path(config["kill_flag"])
    max_wall_s = float(config.get("max_wall_s", 900))
    started = time.time()

    # Keep the worker single-threaded: several workers on a laptop otherwise
    # fight for cores and the wall-clock budget becomes meaningless.
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")

    import torch

    torch.set_num_threads(1)

    from stable_baselines3 import PPO
    from stable_baselines3.common.callbacks import BaseCallback
    from stable_baselines3.common.vec_env import DummyVecEnv

    from ..sim.env import KestrelEnv
    from ..sim.scenario import Scenario

    pool = [Scenario.from_dict(item) for item in config["pool"]]
    rng = np.random.default_rng(int(config.get("seed", 0)))

    def sampler(_rng):
        return pool[int(rng.integers(0, len(pool)))]

    def make_env():
        return KestrelEnv(scenario_sampler=sampler, record=False, terminate_on_fall=True)

    class Stop(BaseCallback):
        def __init__(self):
            super().__init__()
            self.reason: str | None = None

        def _on_step(self) -> bool:
            if self.num_timesteps % 512 != 0:
                return True
            if kill_flag.exists():
                self.reason = "kill_switch"
                return False
            if time.time() - started > max_wall_s:
                self.reason = "wall_clock"
                return False
            return True

    venv = DummyVecEnv([make_env for _ in range(int(config.get("n_envs", 4)))])
    model = PPO(
        "MlpPolicy",
        venv,
        learning_rate=float(config.get("learning_rate", 3e-4)),
        n_steps=int(config.get("n_steps", 512)),
        batch_size=int(config.get("batch_size", 256)),
        gamma=0.99,
        gae_lambda=0.95,
        clip_range=0.2,
        ent_coef=0.0,
        policy_kwargs={"net_arch": [128, 128]},
        seed=int(config.get("seed", 0)),
        verbose=0,
        device="cpu",
    )

    # Zero the action head so the learned policy starts as the baseline. Any
    # improvement is then attributable to learning, not to a lucky init.
    with torch.no_grad():
        model.policy.action_net.weight.zero_()
        model.policy.action_net.bias.zero_()

    callback = Stop()
    status = "completed"
    error = None
    try:
        model.learn(total_timesteps=int(config["timesteps"]), callback=callback, progress_bar=False)
    except Exception as exc:  # noqa: BLE001 - the parent needs the message
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"
    finally:
        venv.close()

    if callback.reason:
        status = callback.reason

    out_model.parent.mkdir(parents=True, exist_ok=True)
    if status in ("completed", "wall_clock", "kill_switch"):
        model.save(str(out_model))

    result = {
        "status": status,
        "error": error,
        "timesteps": int(model.num_timesteps),
        "wall_s": round(time.time() - started, 1),
        "model_path": str(out_model),
        "pool_size": len(pool),
    }
    out_result.parent.mkdir(parents=True, exist_ok=True)
    out_result.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
