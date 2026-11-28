"""SQLite persistence and the append-only audit log.

One connection per thread, WAL mode, and no foreign-key tricks: every row is
readable with the standard ``sqlite3`` CLI, which matters for judges.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Optional

from .. import config

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY,
  mode TEXT,
  created_at REAL,
  updated_at REAL,
  status TEXT,
  stage TEXT,
  config_json TEXT,
  summary_json TEXT,
  error TEXT,
  report_path TEXT,
  heartbeat REAL
);

CREATE TABLE IF NOT EXISTS experiments (
  id TEXT PRIMARY KEY,
  run_id TEXT,
  idx INTEGER,
  kind TEXT,
  status TEXT,
  policy_version TEXT,
  scenario_json TEXT,
  scenario_key TEXT,
  line TEXT,
  severity REAL,
  decision_json TEXT,
  metrics_json TEXT,
  failure_reason TEXT,
  trace_path TEXT,
  error TEXT,
  attempts INTEGER DEFAULT 0,
  created_at REAL,
  started_at REAL,
  finished_at REAL
);

CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT,
  ts REAL,
  level TEXT,
  stage TEXT,
  type TEXT,
  message TEXT,
  data_json TEXT
);

CREATE TABLE IF NOT EXISTS policies (
  version TEXT PRIMARY KEY,
  kind TEXT,
  path TEXT,
  sha256 TEXT,
  parent TEXT,
  status TEXT,
  created_at REAL,
  training_json TEXT,
  verification_json TEXT
);

CREATE TABLE IF NOT EXISTS training_jobs (
  id TEXT PRIMARY KEY,
  run_id TEXT,
  attempt INTEGER,
  status TEXT,
  policy_version TEXT,
  config_json TEXT,
  result_json TEXT,
  started_at REAL,
  finished_at REAL
);

CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY,
  received_at REAL,
  source TEXT,
  filename TEXT,
  status TEXT,
  result_json TEXT,
  run_id TEXT,
  updated_at REAL
);

CREATE TABLE IF NOT EXISTS tool_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT,
  step INTEGER,
  ts REAL,
  stage TEXT,
  tool TEXT,
  saw TEXT,
  decided TEXT,
  args_json TEXT,
  result_json TEXT,
  status TEXT,
  duration_s REAL,
  cpu_s REAL
);

CREATE TABLE IF NOT EXISTS control (
  key TEXT PRIMARY KEY,
  value_json TEXT,
  updated_at REAL
);

CREATE INDEX IF NOT EXISTS events_run ON events(run_id, id);
CREATE INDEX IF NOT EXISTS experiments_run ON experiments(run_id, idx);
CREATE INDEX IF NOT EXISTS tool_calls_run ON tool_calls(run_id, step);
"""


def connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        config.EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(SCHEMA)
        _local.conn = conn
    return conn


def reset_connections() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
        _local.conn = None


def execute(sql: str, params: tuple = ()) -> sqlite3.Cursor:
    conn = connect()
    cur = conn.execute(sql, params)
    conn.commit()
    return cur


def query(sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in connect().execute(sql, params).fetchall()]


def one(sql: str, params: tuple = ()) -> Optional[dict]:
    row = connect().execute(sql, params).fetchone()
    return dict(row) if row else None


def new_id(prefix: str) -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def dumps(value: Any) -> str:
    return json.dumps(value, default=str)


def loads(value: Optional[str]) -> Any:
    return json.loads(value) if value else None


def log_event(run_id: Optional[str], type_: str, message: str, level: str = "info",
              stage: Optional[str] = None, data: Any = None) -> int:
    cur = execute(
        "INSERT INTO events(run_id, ts, level, stage, type, message, data_json) VALUES (?,?,?,?,?,?,?)",
        (run_id, time.time(), level, stage, type_, message, dumps(data) if data is not None else None),
    )
    return int(cur.lastrowid)


def events_since(last_id: int, run_id: Optional[str] = None, limit: int = 500) -> list[dict]:
    if run_id is None:
        rows = query("SELECT * FROM events WHERE id>? ORDER BY id LIMIT ?", (last_id, limit))
    else:
        rows = query("SELECT * FROM events WHERE id>? AND run_id=? ORDER BY id LIMIT ?",
                     (last_id, run_id, limit))
    for row in rows:
        row["data"] = loads(row.pop("data_json"))
    return rows


def set_control(key: str, value: Any) -> None:
    execute(
        "INSERT INTO control(key, value_json, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
        (key, dumps(value), time.time()),
    )


def get_control(key: str, default: Any = None) -> Any:
    row = one("SELECT value_json FROM control WHERE key=?", (key,))
    return loads(row["value_json"]) if row else default
