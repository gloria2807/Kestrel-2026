"""Launch, watch and stop the PPO worker.

Training is the only part of Kestrel that can run for minutes, so it is the
only part that gets its own process. The kill switch and the wall-clock budget
are enforced by killing that process tree, not by asking the model to stop.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

import psutil

from .. import config


def _worker_env() -> dict[str, str]:
    env = dict(os.environ)
    src = str(config.REPO_ROOT / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONUNBUFFERED"] = "1"
    return env


def kill_tree(pid: int) -> list[int]:
    """Kill a process and every child. Returns the PIDs that were killed."""
    killed: list[int] = []
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return killed
    children = parent.children(recursive=True)
    for child in children:
        try:
            child.kill()
            killed.append(child.pid)
        except psutil.NoSuchProcess:
            pass
    try:
        parent.kill()
        killed.append(parent.pid)
    except psutil.NoSuchProcess:
        pass
    return killed


def train_policy(pool: list, timesteps: int, out_model: Path, out_result: Path,
                 kill_flag: Path, n_envs: int = 4, seed: int = 0,
                 max_wall_s: int = 900,
                 on_start: Optional[callable] = None) -> dict:
    cfg = {
        "pool": [scenario.to_dict() for scenario in pool],
        "timesteps": int(timesteps),
        "n_envs": int(n_envs),
        "seed": int(seed),
        "max_wall_s": int(max_wall_s),
        "out_model": str(out_model),
        "out_result": str(out_result),
        "kill_flag": str(kill_flag),
    }
    cfg_path = out_model.with_suffix(".config.json")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    started = time.time()
    proc = subprocess.Popen(
        [sys.executable, "-m", "kestrel.train.worker", str(cfg_path)],
        cwd=str(config.REPO_ROOT),
        env=_worker_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )
    if on_start is not None:
        on_start(proc.pid)

    status = "completed"
    while proc.poll() is None:
        if kill_flag.exists():
            status = "kill_switch"
            kill_tree(proc.pid)
            break
        if time.time() - started > max_wall_s + 30:
            status = "wall_clock"
            kill_tree(proc.pid)
            break
        time.sleep(0.2)

    output = ""
    try:
        output = proc.stdout.read() if proc.stdout else ""
    except Exception:  # noqa: BLE001
        pass

    result: dict
    if out_result.exists():
        result = json.loads(out_result.read_text(encoding="utf-8"))
    else:
        result = {"status": status, "error": (output or "")[-2000:],
                  "timesteps": 0, "wall_s": round(time.time() - started, 1)}
    result["parent_status"] = status
    result["pid"] = proc.pid
    result["output_tail"] = (output or "")[-2000:]
    return result
