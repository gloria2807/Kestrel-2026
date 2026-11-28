"""One active run at a time, in a background thread, with a real kill switch."""
from __future__ import annotations

import threading
import time
from typing import Optional

import psutil

from .. import config
from ..safety import RunConfig, engage_kill, kill_engaged, reset_kill
from ..store import log_event, query
from .runner import Runner


class RunConflict(RuntimeError):
    """A second run was requested while one is active."""


class RunManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread: Optional[threading.Thread] = None
        self.active_run_id: Optional[str] = None
        self.active_pid: Optional[int] = None
        self.state: Optional[dict] = None

    # ------------------------------------------------------------------ start
    def start(self, cfg: RunConfig, trigger: str = "api") -> str:
        with self.lock:
            if self.active_run_id is not None:
                raise RunConflict(f"run {self.active_run_id} is still active")
            if kill_engaged():
                raise RunConflict("kill switch is engaged; reset it before starting a run")
            runner = Runner(cfg, trigger=trigger)
            self.active_run_id = runner.run_id

            def work():
                try:
                    self.state = runner.run()
                finally:
                    with self.lock:
                        self.active_run_id = None

            self.thread = threading.Thread(target=work, name=f"run-{runner.run_id}", daemon=True)
            self.thread.start()
            return runner.run_id

    # ------------------------------------------------------------------- kill
    def kill(self, reason: str = "operator pressed emergency stop") -> dict:
        state = engage_kill("operator", reason)
        killed: list[int] = []
        # Kill the training worker tree as well as asking the run to stop.
        for row in query("SELECT id FROM training_jobs WHERE status='running'"):
            pass
        if self.thread is not None and self.thread.is_alive():
            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    cmdline = " ".join(proc.info.get("cmdline") or [])
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
                if "kestrel.train.worker" in cmdline:
                    try:
                        for child in proc.children(recursive=True):
                            child.kill()
                            killed.append(child.pid)
                        proc.kill()
                        killed.append(proc.pid)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
        log_event(self.active_run_id, "kill_switch", "kill switch engaged", level="warning",
                  data={"reason": reason, "killed_pids": killed})
        return {**state, "killed_pids": killed}

    def reset(self) -> dict:
        return reset_kill("operator")

    # ----------------------------------------------------------------- status
    def status(self) -> dict:
        return {
            "active_run_id": self.active_run_id,
            "kill_engaged": kill_engaged(),
            "thread_alive": bool(self.thread and self.thread.is_alive()),
        }


manager = RunManager()
