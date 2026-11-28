"""Read incident files from the inbox and persist the parsed result.

The inbox is untrusted. Files are read once, size-capped, parsed, and moved to
``processed/``. A file that is quarantined is still moved, with its findings
recorded, so the same report is never parsed twice.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .. import config
from ..safety import confine
from ..store import dumps, execute, new_id
from .parser import ParsedReport, parse_report

MAX_BYTES = 2 * 1024 * 1024


def ingest_file(path: Path, seed: int = 0) -> ParsedReport:
    resolved = confine(path, config.INCIDENT_INBOX)
    size = resolved.stat().st_size
    if size > MAX_BYTES:
        raise ValueError(f"{resolved.name} is {size} bytes; the limit is {MAX_BYTES}")
    raw = resolved.read_bytes()
    return parse_report(raw, filename=resolved.name, seed=seed)


def process_inbox(seed: int = 0, move: bool = True) -> list[dict]:
    config.ensure_dirs()
    results: list[dict] = []
    for path in sorted(config.INCIDENT_INBOX.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        incident_id = new_id("inc")
        started = time.time()
        try:
            report = ingest_file(path, seed=seed)
            status = report.disposition
            result = report.to_dict(include_text=False)
        except Exception as exc:  # noqa: BLE001 - a bad file must not stop the inbox
            report = None
            status = "error"
            result = {"error": f"{type(exc).__name__}: {exc}"}

        execute(
            "INSERT OR REPLACE INTO incidents(id, received_at, source, filename, status, result_json, run_id, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (incident_id, started, "inbox", path.name, status, dumps(result), None, time.time()),
        )
        destination = config.PROCESSED_DIR / f"{incident_id}_{path.name}"
        if move:
            shutil.move(str(path), str(destination))
        results.append({
            "incident_id": incident_id,
            "filename": path.name,
            "status": status,
            "result": result,
            "processed_path": str(destination) if move else str(path),
            "report": report,
        })
    return results
