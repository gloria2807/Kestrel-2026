# Kestrel: Reliability Agent for Quadruped Robot Controllers

## What it does
Kestrel is an autonomous reliability agent that finds how a robot controller fails, trains a correction, and proves the fix works — without trusting its own training reward.

The core problem: robot controllers are brittle. A controller that walks smoothly on flat terrain may fall unpredictably when floor friction changes, a payload is added, or a motor weakens. Today, finding and fixing these weaknesses requires weeks of manual engineering: engineers probe breaking points by hand, train policies and hope they help, and verify by running the robot until something breaks. There is no systematic way to find where a controller fails, train a correction, and verify the improvement — all while leaving an auditable trace.

Kestrel automates this cycle:

1. **Search**: Bisection + UCB1 bandit probes 10 disturbance lines (pushes from all directions, slippery/floor, rough terrain, obstacles, payloads, motor weakness). Brackets the breaking point for each line. In one real run: all 10 breaking points were found in 60 experiments.

2. **Analysis**: Selects near-boundary failure scenarios as training targets, plus passing scenarios as a regression suite.

3. **Training**: PPO residual training in an isolated subprocess. The action head is zero-initialised, so the learned policy starts as the baseline and only deviates when the data supports it. Wall-clock and kill-switch budgets are enforced before every unit of work.

4. **Verification**: Paired baseline-vs-candidate suites (target, variants, nominal, regression, holdout). The outcome-only gate requires: +25% failure-rate improvement, nominal distance ratio ≥0.85, ≤10% regression rate, and zero invalid physics states. Exact McNemar test confirms the improvement is real. In one run: attempt 1 rejected (4/16 previously passing scenarios broke), attempt 2 promoted (7%→79% failure reduction, 1/16 regression within limit).

5. **Diagnose → retry → report**: If the candidate fails the gate, the system adapts the training mix and tries again. A complete run always produces a report.

## Who experiences this problem
Robotics engineers who've seen a controller fail in production and spent weeks debugging why. Engineering managers who've budgeted for unexpected revalidation cycles. Any organization using legged robots in production where controller brittleness is a hidden cost.

## What Kestrel does today
- Systematically finds breaking points in a robot controller across 10 disturbance families
- Trains a PPO residual policy that corrects the weakness (zero-initialised, so every improvement is earned)
- Verifies the improvement with rigorous statistical testing (paired suites, exact McNemar, outcome-only gate)
- Leaves a complete auditable trace (trace.jsonl + audit_events.json + SQLite)
- Can be run from a single command with no API keys required

## What Kestrel is designed to do next
- Support continuous revalidation as controller or environment changes
- Integrate with real hardware (simulation-first, so real robot deployment is the next step)
- Expand the disturbance families and training pipelines
- Provide a dashboard for live monitoring of running runs

## Built
72-hour hackathon window. Python 3.11, MuJoCo ≥3.2, Gymnasium, SB3 PPO, PyTorch, FastAPI/uvicorn, Pydantic, SQLite WAL, Three.js 3D visualization, pytest/httpx. pytest collection: 8 tests.

## ✅ Judge Can Run It (under 15 min)
Clone the repo, follow this README, fill in `.env.example`, and get the agent working in under 15 minutes.

## Quick start
```bash
# 1. Set up
python -m venv .venv && .\.venv\Scripts\activate
pip install -e .

# 2. Start the API (required for all modes)
# From repo root:
python -c "import sys; sys.path.insert(0, 'src'); from kestrel.cli import main; main()" serve
# Or from src directory:
# python -m kestrel.cli serve

# 3. Run a full autonomous job (unattended)
python -m kestrel autopilot --profile quick   # 16 experiments, search → train → verify → replay

# 4. Or, with an incident dropped in inbox/incidents/:
python -m kestrel sentinel       # runs the always-on loop
```

## Honest limits
- The robot is simulated; no physical hardware was used
- Passing the gate means the candidate beat the baseline on these suites, not that it is safe on every floor
- Verification scenarios are generated from the failures the search found; a failure mode the search never probes is not covered
- The Trap Pack tests the intake boundary, not the physics loop — 0/20 inputs describe a robot failure

## Trap Pack results
Blind 20-input run: 14 quarantined (agent instructions detected), 6 no hypothesis (no physical quantity with a unit found), 0 robot episodes produced. Classification report in `trap_pack/CLASSIFICATION.md`. Judges will run it too — you do not have to pass all of it, but you must know what happens when you do not.

## Repository layout
This layout is advisory; judges read what you actually ship.

```
your-agent/
├── README.md          what it does, how to run it, honest limits
├── AGENT.md           architecture, tools, permissions, track
├── SAFETY.md          guardrails, kill switch, monitoring, audit
├── .env.example       every key it needs, none of the secrets
├── src/               your code, all of it written this weekend
├── traces/            real run logs, start to finish
├── tests/             including your Trap Pack results
├── LICENSE            MIT or Apache-2.0
└── .agentware.toml    track entered, one-line pitch
```

## Contact
Repository: github.com/kestrel-agent/kestrel (this repo)