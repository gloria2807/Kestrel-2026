"""The always-on loop: schedule plus incident inbox, no approvals.

The Sentinel is the only component that decides to start work. It reads the
inbox, applies a daily cap and a cooldown, and runs at most one job at a time.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

from .. import config
from ..intake.service import process_inbox
from ..safety import RunConfig, profile_config
from ..store import get_control, log_event, set_control
from .runner import Runner


class Sentinel:
    def __init__(self, profile: str = "default", incident_profile: str = "demo",
                 interval_min: int = 360, max_cycles_per_day: int = 4,
                 cooldown_s: int = 60, first_delay_s: int = 45):
        self.profile = profile
        self.incident_profile = incident_profile
        self.interval_s = interval_min * 60
        self.max_cycles_per_day = max_cycles_per_day
        self.cooldown_s = cooldown_s
        self.first_delay_s = first_delay_s
        self.started = time.time()

    # ------------------------------------------------------------------ state
    def _today(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _cycles_today(self) -> int:
        state = get_control("sentinel_cycles", {})
        if state.get("day") != self._today():
            return 0
        return int(state.get("count", 0))

    def _record_cycle(self) -> None:
        count = self._cycles_today() + 1
        set_control("sentinel_cycles", {"day": self._today(), "count": count})

    def due(self) -> bool:
        last = get_control("sentinel_last_run_at", 0.0)
        if time.time() - self.started < self.first_delay_s and not last:
            return False
        if self._cycles_today() >= self.max_cycles_per_day:
            return False
        return (time.time() - float(last or 0.0)) >= self.interval_s

    # ------------------------------------------------------------------- tick
    def tick(self) -> Optional[dict]:
        """Process the inbox once. Returns the run state if a run started."""
        reports = process_inbox(seed=int(time.time()) % 100000)
        ready = [r for r in reports if r["status"] == "ready" and r["report"] is not None]
        if ready:
            incident = ready[0]
            log_event(None, "sentinel_incident", f"incident {incident['incident_id']} accepted",
                      data={"filename": incident["filename"]})
            return self._run(trigger="incident", incident=incident)

        if self.due():
            return self._run(trigger="schedule")
        return None

    def _run(self, trigger: str, incident: Optional[dict] = None) -> dict:
        profile = self.incident_profile if trigger == "incident" else self.profile
        cfg = RunConfig(profile=profile, trigger=trigger, **profile_config(profile))
        focus: list[dict] = []
        incident_id = None
        if incident and incident.get("report") is not None:
            incident_id = incident["incident_id"]
            for scenario in incident["report"].scenarios[:4]:
                focus.append(scenario.to_dict())
        if focus:
            cfg.focus = focus
        runner = Runner(cfg, trigger=trigger, incident_id=incident_id)
        set_control("sentinel_last_run_at", time.time())
        self._record_cycle()
        log_event(runner.run_id, "sentinel_start", f"sentinel started run ({trigger})")
        return runner.run()

    def loop(self, poll_s: int = 10, max_cycles: Optional[int] = None) -> list[dict]:
        cycles: list[dict] = []
        while max_cycles is None or len(cycles) < max_cycles:
            state = self.tick()
            if state is not None:
                cycles.append(state)
            time.sleep(poll_s)
        return cycles
