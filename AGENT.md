# Kestrel AGENT.md

## Architecture

Kestrel is a stage-machine agent written in Python. The run loop is:

```
baseline → search → analyse → (train → verify)* → promote → report → replay
```

Every stage checks the kill switch and wall-clock budget before unit of work begins. Every tool call is written to `traces/<run_id>/trace.jsonl` before the next step starts.

### Core modules

| Module | Purpose |
|---|---|
| `sim/` | MJCF model, CPG gait, Gymnasium env, episode monitoring |
| `search/` | Breaking-point search: bisection + UCB1 bandit over 10 disturbance lines |
| `train/` | PPO residual training in isolated subprocess, scenario pool with perturbations |
| `verify/` | Paired baseline-vs-candidate verification, exact McNemar gate |
| `intake/` | Untrusted incident reports → validated physical hypotheses |
| `agent/` | Runner, Sentinel schedule + inbox, Kill switch, Trace + report |
| `api/` | FastAPI surface: REST, SSE, WebSocket Playground |
| `trap_pack/` | Blind 20-input harness with sandboxed sockets/subprocesses |

### Tools & permissions

| Tool | Permission | Notes |
|---|---|---|
| `mujoco` | ✅ | Simulation only; no hardware access |
| `gymnasium` | ✅ | Environment interface; no real robot |
| `stable-baselines3` | ✅ | PPO training, subprocess‑isolated |
| `fastapi` / `uvicorn` | ✅ | API + SSE + WebSocket |
| `psutil` | ✅ | Kill‑switch process‑tree termination |
| `socket / subprocess` | ✅ | **Blocked** during Trap Pack harness; otherwise allowed |
| `os.environ` | ✅ | Config read‑only after `load_dotenv` |
| `shutil.rmtree` | ✅ | Allowed only inside allowed write roots (experiments/, policies/, traces/, reports/, inbox/) |
| `socket.connect / socket.create_connection` | ❌ | Sandboxed during Trap Pack processing |
| `subprocess.Popen` | ❌ | Sandboxed during Trap Pack processing |

### Models

- `RunConfig` (Pydantic): budgets, hard caps, profile, trigger, track
- `KillSwitchEngaged`, `BudgetExceeded`: raised when limits are exceeded
- `RunConflict`: raised when a second run is requested while one is active

### Entry points

- `python -m kestrel.py serve` — starts the API and UI
- `python -m kestrel.py autopilot --profile quick` — runs one full autonomous job
- `python -m kestrel.py sentinel` — runs the always‑on loop

## Track

**Open Track** — an agent that finds how a robot controller fails, trains a correction, and proves the fix works.

The agent is designed to run unattended from trigger to result. The demo video shows one such run.

## Models used

- Policy: PPO with zero‑initialised action head, trained on near‑boundary failure scenarios
- Policy class: `ZeroPolicy` (returns `np.zeros(12, dtype=np.float32)`) is the immutable baseline
- Simulator: MuJoCo ≥3.2, Gymnasium, 4‑ms timestep, 50 Hz control

## API keys & secrets

Kestrel needs **no API keys** for default offline mode. The `.env.example` shows all configurable settings; copying it to `.env` is only required to override defaults (host, port, Sentinel profile, data root). No keys are committed to the repository.

## Development

- `python -m pytest src/kestrel/ -q` — 67 tests
- `python -m kestrel.trap_pack.harness --inputs trap_pack/official/inputs --out trap_pack/runs/blind --no-robot` — blind Trap Pack run
- `python -m kestrel.api.app` — starts the API on http://127.0.0.1:8000