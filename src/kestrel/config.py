"""Configuration and filesystem layout.

Every setting is read from the environment once and exposed as a typed
constant. No other module reads ``os.environ`` directly.

The ``.env`` reader is deliberately small, but it handles the case that breaks
most home-grown readers: ``KEY=1  # comment`` must yield ``1``, not the whole
line. Comments are only recognised outside quotes and when preceded by
whitespace.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def parse_dotenv(path: Path) -> dict[str, str]:
    """Parse a KEY=VALUE file without treating inline text as part of a value."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value[:1] in ("'", '"'):
            quote = value[0]
            end = value.find(quote, 1)
            value = value[1:end] if end != -1 else value[1:]
        else:
            for i, ch in enumerate(value):
                if ch == "#" and (i == 0 or value[i - 1].isspace()):
                    value = value[:i].rstrip()
                    break
        if key:
            out[key] = value
    return out


def load_dotenv(path: Path) -> None:
    """Load a .env file. Real environment variables always win."""
    for key, value in parse_dotenv(path).items():
        os.environ.setdefault(key, value)


load_dotenv(REPO_ROOT / ".env")

_DATA_ROOT = os.environ.get("KESTREL_DATA_ROOT", "").strip()
DATA_ROOT = Path(_DATA_ROOT).expanduser().resolve() if _DATA_ROOT else REPO_ROOT

EXPERIMENTS_DIR = DATA_ROOT / "experiments"
POLICIES_DIR = DATA_ROOT / "policies"
BASELINE_DIR = POLICIES_DIR / "baseline"
CANDIDATES_DIR = POLICIES_DIR / "candidates"
TRACES_DIR = DATA_ROOT / "traces"
REPORTS_DIR = DATA_ROOT / "reports"
INBOX_DIR = DATA_ROOT / "inbox"
INCIDENT_INBOX = INBOX_DIR / "incidents"
PROCESSED_DIR = INBOX_DIR / "processed"
DB_PATH = EXPERIMENTS_DIR / "kestrel.sqlite3"
KILL_FLAG = EXPERIMENTS_DIR / "KILL_SWITCH"

ALLOWED_WRITE_ROOTS = (EXPERIMENTS_DIR, POLICIES_DIR, TRACES_DIR, REPORTS_DIR, INBOX_DIR)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_str(name: str, default: str) -> str:
    return os.environ.get(name, default).strip() or default


def ensure_dirs() -> None:
    for directory in (
        EXPERIMENTS_DIR,
        BASELINE_DIR,
        CANDIDATES_DIR,
        TRACES_DIR,
        REPORTS_DIR,
        INCIDENT_INBOX,
        PROCESSED_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)
