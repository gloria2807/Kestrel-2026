"""Append-only tool trace: what the agent saw, decided, and what happened.

One JSON object per line, plus a row in the ``tool_calls`` table. The trace is
written before the next step starts, so a killed run still leaves a readable
account of everything it did.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from .. import config
from ..store import dumps, execute


class Trace:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.directory = config.TRACES_DIR / run_id
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "trace.jsonl"
        self.step = 0

    def record(self, stage: str, tool: str, saw: Any, decided: Any,
               args: Optional[dict] = None, result: Any = None,
               status: str = "ok", duration_s: float = 0.0) -> dict:
        self.step += 1
        row = {
            "run_id": self.run_id,
            "step": self.step,
            "ts": round(time.time(), 3),
            "stage": stage,
            "tool": tool,
            "saw": saw,
            "decided": decided,
            "args": args or {},
            "result": result,
            "status": status,
            "duration_s": round(duration_s, 3),
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, default=str) + "\n")
        execute(
            "INSERT INTO tool_calls(run_id, step, ts, stage, tool, saw, decided, args_json, result_json, status, duration_s) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (self.run_id, self.step, row["ts"], stage, tool,
             _text(saw), _text(decided), dumps(args or {}), dumps(result), status, row["duration_s"]),
        )
        return row

    def index(self) -> dict:
        rows = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        return {"run_id": self.run_id, "tool_trace": "trace.jsonl", "steps": len(rows)}


def _text(value: Any, limit: int = 500) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text[:limit]
