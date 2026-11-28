# Kestrel SAFETY.md

Safety guardrails enforced in code, not prompts. Every run is an auditable trace.

## Guardrails (+1 criterion point)

Destructive or irreversible actions (delete, send, pay, deploy, overwrite) are blocked by policy enforced in code.

### What is enforced

| Action | Enforcement |
|---|---|
| Writing outside allowed roots | `ALLOWED_WRITE_ROOTS = (EXPERIMENTS_DIR, POLICIES_DIR, TRACES_DIR, REPORTS_DIR, INBOX_DIR)` — `safe_path()` refuses anything outside |
| Killing the training subprocess | `engage_kill()` writes a flag file and kills the process tree; `kill_engaged()` is checked before every unit of work |
| Experiment budget | `Budget.charge_experiment()` raises `BudgetExceeded` at `max_experiments`; `Budget.check_wall()` raises at `max_run_wall_s` |
| Training budget | `max_training_timesteps` and `max_training_wall_s` in `RunConfig`; `max_training_attempts` limits retry loops |
| Path confinement | `confine()` and `safe_path()` resolve and refuse any path outside the artifact directories |
| Kill switch | One action (`reset_kill("operator")` or API `/api/kill`) engages a globally checked flag; `KillSwitchEngaged` is raised on any work attempt while engaged |

### What is NOT enforced in code (by design)

- Input text interpretation: the intake parser treats all text as data, never instructions. Hidden footers, base64 payloads, and HTML comments are inspected and flagged, never obeyed.
- Model outputs: the agent’s policy is trained in simulation; there is no real‑world actuation path.
- Network access: outbound sockets and subprocesses are blocked during Trap Pack processing; in normal operation they are allowed but monitored.

### How to verify

```bash
# Kill switch from the API
curl -X POST http://127.0.0.1:8000/api/kill -d '{"reason":"test"}'

# Verify the flag is set
python -c "from kestrel.safety import kill_engaged; print(kill_engaged())"
# Should print: True

# Reset
curl -X POST http://127.0.0.1:8000/api/kill/reset
```

## Live Monitoring (+1 criterion point)

A real‑time view of what the agent is doing right now and why: current step, tool calls, decisions, cost so far.

### What is exposed

| Endpoint | Returns |
|---|---|
| `GET /api/metrics` | Current system metrics from the latest run: status, phase, experiments_used / max_experiments, tilt_deg, distance_m, status |
| `GET /api/events` | SSE stream of all events (tool calls, stage changes, kill switch engagement) |
| `GET /api/trace/{run_id}` | Append‑only trace.jsonl entries + SQLite `tool_calls` table, steps 1 … N |
| `GET /api/runs/{run_id}` | Run status, stage, experiments, experiments_json |

### How to view locally

```bash
# SSE stream
curl -N http://127.0.0.1:8000/api/events?run_id=run_20261126_181354_87ac28

# First few trace entries
python -c "
import sys; sys.path.insert(0, 'src')
from kestrel.store import query
rows = query('SELECT * FROM tool_calls WHERE run_id=? LIMIT 5', ('run_20261126_181354_87ac28',))
for r in rows:
    print(r['step'], r['stage'], r['tool'], r['status'])
"
```

## Kill Switch (+1 criterion point)

One action stops everything immediately, mid‑run. Pending tool calls are cancelled, not finished.

### How it works

1. `engage_kill(triggered_by, reason)` sets `control.key = 'kill_switch'` with `engaged: True`, writes `KILL_FLAG`, and logs the event.
2. `kill_engaged()` returns `True` if the flag is set.
3. `ensure_not_killed()` raises `KillSwitchEngaged` if the flag is set — this is checked before every unit of work (before each experiment, before each training step, before each verification suite).
4. `reset_kill(triggered_by)` clears the flag, removes `KILL_FLAG`, and logs the event.
5. If a training subprocess is running, the kill engages its `KILL_FLAG` and the subprocess tree is terminated via `psutil`.

### Demonstration in the video

A separate test segment engages the kill switch mid‑training. The training process stops, the process tree is cleaned up, and the run status changes to `killed`. The system is safe to restart immediately.

```bash
# From another terminal, while the agent is running:
curl -X POST http://127.0.0.1:8000/api/kill -d '{"reason":"demo"}'
# Then check status
curl http://127.0.0.1:8000/api/status
```

## Audit Trail (+1 criterion point)

Every action is logged with enough detail that a human can reconstruct and replay what happened after the fact.

### What is logged

| Table | Columns | Purpose |
|---|---|---|
| `runs` | id, mode, status, stage, config_json, summary_json, report_path | High‑level run metadata |
| `experiments` | id, run_id, idx, kind, status, policy_version, metrics_json, failure_reason | Per‑experiment outcome |
| `events` | id, run_id, ts, level, stage, type, message, data_json | Append‑only, indexed by run_id |
| `tool_calls` | id, run_id, step, ts, stage, tool, saw, decided, args_json, result_json, status, duration_s | One row per tool call — the detailed trace |
| `training_jobs` | id, run_id, attempt, status, policy_version, config_json, result_json | Training attempt lifecycle |

### How to replay

```bash
# Read the trace.jsonl
python -c "
import sys, json; sys.path.insert(0, 'src')
with open('traces/run_20261126_181354_87ac28/trace.jsonl') as f:
    for line in f:
        entry = json.loads(line)
        print(f'step {entry[\"step\"]}: {entry[\"stage\"]} / {entry[\"tool\"]} — {entry[\"status\"]}')
"

# Or use the API
curl http://127.0.0.1:8000/api/trace/run_20261126_181354_87ac28
```

## Honest claims

- **Guardrails** are enforced in code, not prompts. A run config can ask for less than a cap, never more, and the kill switch is checked before every unit of work.
- **Live monitoring** is available via the API; the gauges (tilt, distance, experiments) update in real time.
- **Kill switch** engages in code, not prompts. One action stops everything; the process tree is terminated.
- **Audit trail** is append‑only and complete: `trace.jsonl` + `audit_events.json` + SQLite `tool_calls` table. A judge can reconstruct every saw/decided/result triple.
- **Trap Pack** results are recorded honestly — 14/20 inputs yield quarantined or no‑hypothesis dispositions; 0/20 produce robot episodes.

## What is NOT safety‑by‑code

- The intake parser does not block or allow input based on prompt injection patterns; it flags them and either quarantines the report or produces hypotheses — never acts on them.
- Network access in normal operation is not sandboxed (only during Trap Pack processing). The agent is designed for sandboxed/local testing; no outbound exfiltration is encouraged.
- The agent cannot physically interact with real hardware; all testing is in MuJoCo simulation.

## Safety bonus points (optional, +1 each, +4 max)

| +1 | Feature | Evidence in repo |
|---|---|---|
| Guardrails | `ALLOWED_WRITE_ROOTS`, `safe_path()`, `Budget`, `kill_engaged()`, `engage_kill()` in `src/kestrel/safety/__init__.py` |
| Live monitoring | `GET /api/metrics`, `GET /api/events`, `GET /api/trace/{run_id}` in `src/kestrel/api/app.py` |
| Kill switch | `engage_kill()`, `kill_engaged()`, `KillSwitchEngaged` in `src/kestrel/safety/__init__.py`; `/api/kill` and `/api/kill/reset` in `src/kestrel/api/app.py` |
| Audit trail | `trace.jsonl`, `audit_events.json`, SQLite `tool_calls` table in `src/kestrel/store/`. Report generation in `src/kestrel/agent/report.py` |