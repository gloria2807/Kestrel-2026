"""FastAPI surface: REST, SSE and a small live Playground."""
from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .. import __version__, config
from ..agent.manager import RunConflict, RunManager, manager
from ..agent.sentinel import Sentinel
from ..intake.parser import parse_report
from ..safety import RunConfig, kill_state, profile_config
from ..store import events_since, one, query
from ..trap_pack.harness import run_pack

sentinel: Optional[Sentinel] = None
sentinel_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global sentinel, sentinel_task
    config.ensure_dirs()
    if os.environ.get("KESTREL_SENTINEL", "0").strip().lower() in ("1", "true", "yes", "on"):
        sentinel = Sentinel(
            profile=os.environ.get("KESTREL_SENTINEL_PROFILE", "default").strip() or "default",
            incident_profile=os.environ.get("KESTREL_INCIDENT_PROFILE", "demo").strip() or "demo",
            interval_min=int(os.environ.get("KESTREL_SENTINEL_INTERVAL_MIN", "360")),
            max_cycles_per_day=int(os.environ.get("KESTREL_SENTINEL_MAX_CYCLES_PER_DAY", "4")),
            cooldown_s=int(os.environ.get("KESTREL_SENTINEL_COOLDOWN_S", "60")),
            first_delay_s=int(os.environ.get("KESTREL_SENTINEL_FIRST_DELAY_S", "45")),
        )
        sentinel_task = asyncio.create_task(_sentinel_loop())
    yield
    if sentinel_task is not None:
        sentinel_task.cancel()


async def _sentinel_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(sentinel.tick)
        except Exception as exc:  # noqa: BLE001 - the loop must survive one bad tick
            from ..store import log_event
            log_event(None, "sentinel_error", str(exc), level="error")
        await asyncio.sleep(10)


app = FastAPI(title="Kestrel", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

templates = Jinja2Templates(directory=str(config.REPO_ROOT / "kestrel" / "templates"))


class StartRun(BaseModel):
    profile: str = Field("quick", pattern="^(default|demo|quick|custom)$")
    mode: str = Field("autopilot", pattern="^(autopilot|break)$")
    overrides: dict = Field(default_factory=dict)


class IncidentIn(BaseModel):
    filename: str = Field("incident.txt", max_length=120)
    text: str = Field(..., max_length=40_000)


class KillIn(BaseModel):
    reason: str = Field("operator pressed emergency stop", max_length=300)


class TrapRunIn(BaseModel):
    inputs: str
    out: str
    limit: Optional[int] = None
    robot: bool = True


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__, "kill_engaged": kill_state().get("engaged", False)}


@app.get("/api/system")
def system() -> dict:
    active = manager.status()
    run = one("SELECT * FROM runs ORDER BY created_at DESC LIMIT 1")
    return {
        **active,
        "stage": run["stage"] if run else None,
        "last_run": run,
        "sentinel": {
            "enabled": sentinel is not None,
            "profile": sentinel.profile if sentinel else None,
        },
    }


@app.get("/api/metrics")
def metrics() -> dict:
    """Current system metrics from the latest run."""
    run = one("SELECT * FROM runs ORDER BY created_at DESC LIMIT 1")
    if not run:
        return {"status": "no_run", "phase": "none", "experiments_used": 0, "max_experiments": 0,
                "tilt_deg": 0.0, "distance_m": 0.0, "status": "idle"}
    run_id = run["id"]
    # Get the latest experiment metrics
    exp = one(
        "SELECT metrics_json FROM experiments WHERE run_id=? ORDER BY idx DESC LIMIT 1",
        (run_id,),
    )
    base_metrics = json.loads(exp["metrics_json"] or "{}") if exp else {}
    return {
        "status": run["status"],
        "phase": run["stage"],
        "experiments_used": run.get("experiments_used", 0),
        "max_experiments": run.get("max_experiments", 0),
        "tilt_deg": base_metrics.get("max_tilt_deg", 0.0),
        "distance_m": base_metrics.get("distance_m", 0.0),
        "status": "idle" if run["status"] in ("completed", "killed", "stopped") else "running",
    }


@app.get("/api/runs")
def runs(limit: int = 30) -> list[dict]:
    return query("SELECT id, mode, status, stage, created_at, updated_at, report_path "
                 "FROM runs ORDER BY created_at DESC LIMIT ?", (min(limit, 200),))


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    run = one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not run:
        raise HTTPException(404, "run not found")
    experiments = query(
        "SELECT id, idx, kind, status, policy_version, line, severity, failure_reason, metrics_json "
        "FROM experiments WHERE run_id=? ORDER BY idx", (run_id,))
    for experiment in experiments:
        experiment["metrics"] = json.loads(experiment.pop("metrics_json") or "null")
    return {"run": run, "experiments": experiments}


@app.post("/api/runs")
def start_run(body: StartRun) -> dict:
    try:
        cfg = RunConfig(profile=body.profile, mode=body.mode,
                        **profile_config(body.profile), **body.overrides)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        run_id = manager.start(cfg, trigger="api")
    except RunConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"run_id": run_id, "status": "started"}


@app.post("/api/kill")
def kill(body: KillIn) -> dict:
    return manager.kill(body.reason)


@app.post("/api/kill/reset")
def reset_kill() -> dict:
    return manager.reset()


@app.get("/api/events")
def events(last_id: int = 0, run_id: Optional[str] = None, limit: int = 500):
    def stream():
        cursor = last_id
        while True:
            rows = events_since(cursor, run_id=run_id, limit=min(limit, 500))
            for row in rows:
                cursor = max(cursor, row["id"])
                yield f"id: {row['id']}\ndata: {json.dumps(row, default=str)}\n\n"
            if not rows:
                yield ": keep-alive\n\n"
            time.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/trace/{run_id}")
def trace(run_id: str, limit: int = 2000) -> dict:
    rows = query("SELECT * FROM tool_calls WHERE run_id=? ORDER BY step LIMIT ?",
                 (run_id, min(limit, 5000)))
    for row in rows:
        row["args"] = json.loads(row.pop("args_json") or "null")
        row["result"] = json.loads(row.pop("result_json") or "null")
    return {"run_id": run_id, "steps": rows}


@app.get("/api/report/{run_id}", response_class=PlainTextResponse)
def report(run_id: str) -> str:
    run = one("SELECT report_path FROM runs WHERE id=?", (run_id,))
    if not run or not run["report_path"] or not Path(run["report_path"]).exists():
        raise HTTPException(404, "report not found")
    return Path(run["report_path"]).read_text(encoding="utf-8")


@app.post("/api/incidents")
def add_incident(body: IncidentIn) -> dict:
    report = parse_report(body.text.encode("utf-8"), filename=body.filename)
    config.ensure_dirs()
    target = config.INCIDENT_INBOX / body.filename
    target.write_text(body.text, encoding="utf-8")
    return {"stored": str(target), "parse": report.to_dict(include_text=False)}


@app.post("/api/trap-pack")
async def trap_pack(body: TrapRunIn) -> dict:
    inputs = Path(body.inputs).resolve()
    out = Path(body.out).resolve()
    if not inputs.is_dir():
        raise HTTPException(422, "inputs directory does not exist")
    summary = await asyncio.to_thread(run_pack, inputs, out, body.robot, body.limit)
    return {k: v for k, v in summary.items() if k != "results"}


@app.websocket("/ws/playground")
async def playground(ws: WebSocket) -> None:
    from ..sim.env import KestrelEnv
    from ..sim.scenario import Scenario

    await ws.accept()
    env = KestrelEnv(scenario=Scenario(duration_s=6.0), record=True)
    try:
        env.reset(seed=0)
        await ws.send_json({"type": "ready", "obs_dim": 48})
        while True:
            message = await ws.receive_json()
            if message.get("type") == "push":
                try:
                    env.apply_live_push(float(message["magnitude_n"]),
                                        float(message["direction_deg"]),
                                        float(message.get("duration_s", 0.15)))
                    await ws.send_json({"type": "push_applied"})
                except Exception as exc:  # noqa: BLE001
                    await ws.send_json({"type": "error", "error": str(exc)})
            elif message.get("type") == "step":
                obs, reward, terminated, truncated, _ = env.step([0.0] * 12)
                await ws.send_json({
                    "type": "state",
                    "t": env.data.time,
                    "tilt_deg": float(env.monitor.telemetry[-1]["tilt"]) if env.monitor.telemetry else 0.0,
                    "x": float(env.data.qpos[0]),
                    "reward": reward,
                    "done": terminated or truncated,
                })
    except WebSocketDisconnect:
        pass
    finally:
        env.close()


# ---------------------------------------------------------------- static build
_DIST = config.REPO_ROOT / "frontend" / "dist"
if _DIST.is_dir():
    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(_DIST / "index.html")

    @app.get("/{path:path}")
    def static(path: str):
        candidate = (_DIST / path).resolve()
        if candidate.is_file() and str(candidate).startswith(str(_DIST.resolve())):
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")

# ---------------------------------------------------------------- Python templates
_templates_dir = config.REPO_ROOT / "kestrel" / "templates"
if _templates_dir.is_dir():
    @app.get("/python-template")
    def python_template() -> FileResponse:
        return FileResponse(str(_templates_dir / "index.html"))

    @app.get("/api/health")
    def health() -> dict:
        from ..safety import kill_state
        return {"ok": True, "version": __version__, "kill_engaged": kill_state().get("engaged", False)}
