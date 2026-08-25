#!/usr/bin/env python3
"""One supervisor tick: ACT, then auto-schedule the next wake (or stop)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.act import extract_nudge  # noqa: E402
from adapters.auto import AutoTickRequest, run_tick  # noqa: E402
from adapters.common import resolve_kind  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Auto tick: nudge/resume the worker, then self-wake. Never sleep()."
    )
    parser.add_argument("--mode", default="auto", help="auto (default) or manual")
    parser.add_argument(
        "--host",
        default="auto",
        help="Supervisor host: auto|cursor-cloud|cursor|claude|grok-build|grok-bot|codex",
    )
    parser.add_argument("--kind", default="workspace-only", help="Main-session kind")
    parser.add_argument("--id", dest="session_id", default="", help="Main session / agent id")
    parser.add_argument("--status", default="", help="Worker run state")
    parser.add_argument("--verdict", default="", help="Stuck verdict from OVERVIEW.md")
    parser.add_argument("--workspace", default=".", help="Worker workspace")
    parser.add_argument("--directives", help="DIRECTIVES.md for the nudge")
    parser.add_argument("--message", help="Override nudge text")
    parser.add_argument("--run-dir", help=".supervisor/<run-id>/ for logs")
    parser.add_argument("--run-id", default="", help="Supervisor run id")
    parser.add_argument("--growing", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    directives = ""
    directives_path = Path(args.directives) if args.directives else None
    if directives_path and directives_path.is_file():
        directives = directives_path.read_text(encoding="utf-8", errors="replace")
    message = args.message or extract_nudge(
        directives, path=str(directives_path) if directives_path else ""
    )
    run_dir = args.run_dir
    if run_dir is None and directives_path:
        run_dir = str(directives_path.parent)
    run_id = args.run_id or (Path(run_dir).name if run_dir else "")

    result = run_tick(
        AutoTickRequest(
            mode=args.mode,
            host=args.host,
            kind=resolve_kind(args.kind) if args.kind != "auto" else "workspace-only",
            id=args.session_id,
            status=args.status,
            verdict=args.verdict,
            message=message,
            workspace=args.workspace,
            run_id=run_id,
            run_dir=run_dir or "",
            growing=args.growing,
            dry_run=args.dry_run,
        )
    )
    payload = result.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        act = result.act
        sched = result.schedule
        if act:
            print(
                f"act={act.action}  kind={act.kind}  id={act.id or '-'}  "
                f"backend={act.backend}"
            )
        print(
            f"schedule={sched.action}  mode={sched.mode}  backend={sched.backend}  "
            f"delay={sched.delay_seconds}s  slept={sched.slept_seconds}s  "
            f"host_tool={sched.host_tool or 'none'}"
        )
        print(f"  reason={sched.reason}")
        if run_dir:
            print(f"  run_dir={run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
