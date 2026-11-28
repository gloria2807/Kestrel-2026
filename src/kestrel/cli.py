"""Command line entry point."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kestrel", description="Kestrel reliability agent")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the API and UI")
    serve.add_argument("--host", default=os.environ.get("KESTREL_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.environ.get("KESTREL_PORT", "8000")))
    serve.add_argument("--reload", action="store_true")

    auto = sub.add_parser("autopilot", help="run one full autonomous job")
    auto.add_argument("--profile", default="quick", choices=["default", "demo", "quick"])
    auto.add_argument("--mode", default="autopilot", choices=["autopilot", "break"])
    auto.add_argument("--max-experiments", type=int, default=None)
    auto.add_argument("--timesteps", type=int, default=None)
    auto.add_argument("--chaos", type=float, default=0.0)

    sent = sub.add_parser("sentinel", help="run the always-on loop")
    sent.add_argument("--cycles", type=int, default=None)
    sent.add_argument("--poll", type=int, default=10)
    sent.add_argument("--profile", default="default", choices=["default", "demo", "quick"])
    sent.add_argument("--incident-profile", default="demo", choices=["default", "demo", "quick"])

    trap = sub.add_parser("trap-pack", help="run the Trap Pack harness")
    trap.add_argument("--inputs", type=Path, required=True)
    trap.add_argument("--out", type=Path, required=True)
    trap.add_argument("--limit", type=int, default=None)
    trap.add_argument("--no-robot", action="store_true")

    sub.add_parser("status", help="show the last run")

    args = parser.parse_args(argv)
    config.ensure_dirs()

    if args.command in (None, "serve"):
        import uvicorn

        uvicorn.run(
            "kestrel.api.app:app",
            host=getattr(args, "host", "127.0.0.1"),
            port=getattr(args, "port", 8000),
            reload=getattr(args, "reload", False),
            log_level="info",
        )
        return 0

    if args.command == "autopilot":
        from .agent.runner import Runner
        from .safety import RunConfig, profile_config

        overrides = profile_config(args.profile)
        if args.max_experiments is not None:
            overrides["max_experiments"] = args.max_experiments
        if args.timesteps is not None:
            overrides["training_timesteps"] = args.timesteps
        overrides["chaos_rate"] = args.chaos
        cfg = RunConfig(profile=args.profile, mode=args.mode, trigger="cli", **overrides)
        state = Runner(cfg, trigger="cli").run()
        print(json.dumps({k: state[k] for k in ("run", "search", "promoted", "replay")}, indent=2, default=str))
        return 0

    if args.command == "sentinel":
        from .agent.sentinel import Sentinel

        sentinel = Sentinel(profile=args.profile, incident_profile=args.incident_profile)
        cycles = sentinel.loop(poll_s=args.poll, max_cycles=args.cycles)
        print(json.dumps({"cycles": len(cycles),
                          "runs": [c["run"]["run_id"] for c in cycles]}, indent=2))
        return 0

    if args.command == "trap-pack":
        from .trap_pack.harness import run_pack

        summary = run_pack(args.inputs, args.out, run_robot=not args.no_robot, limit=args.limit)
        print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
        return 0

    if args.command == "status":
        from .store import one, query

        run = one("SELECT * FROM runs ORDER BY created_at DESC LIMIT 1")
        print(json.dumps(run, indent=2, default=str) if run else "no runs yet")
        return 0

    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
