#!/usr/bin/env python3
"""Deliver DIRECTIVES.md into the main session when a backend can send/resume."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.act import (  # noqa: E402
    ActRequest,
    act,
    append_act_log,
    extract_nudge,
    write_pending_send,
)
from adapters.common import resolve_kind  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="ACT: write/deliver a supervisor directive. Does not become the implementer."
    )
    parser.add_argument("--kind", required=True, help="Target kind or alias")
    parser.add_argument("--id", dest="session_id", default="", help="Main session / agent id")
    parser.add_argument(
        "--status",
        default="",
        help="Worker run state: running|paused|idle|waiting|finished|...",
    )
    parser.add_argument("--verdict", default="", help="Stuck verdict from OVERVIEW.md")
    parser.add_argument(
        "--intent",
        default="",
        help="nudge|resume|pause|record. record = on-route (no send). pause = stop at next node.",
    )
    parser.add_argument("--workspace", default=".", help="Worker workspace (git optional)")
    parser.add_argument("--directives", help="DIRECTIVES.md to turn into the nudge")
    parser.add_argument("--message", help="Override nudge text (still redacted in the log)")
    parser.add_argument("--log", help="Append JSONL act log (default: next to directives)")
    parser.add_argument("--pending", help="Write PENDING_SEND.json when a host tool is required")
    parser.add_argument("--growing", action="store_true", help="Transcript is still growing")
    parser.add_argument("--force", action="store_true", help="Nudge even on healthy/slow")
    parser.add_argument(
        "--interrupt",
        action="store_true",
        help="User asked to interrupt a running turn. Default is wait/queue.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Decide and log without sending")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    kind = resolve_kind(args.kind)
    directives_path = Path(args.directives) if args.directives else None
    directives = ""
    if directives_path and directives_path.is_file():
        directives = directives_path.read_text(encoding="utf-8", errors="replace")
    message = args.message or extract_nudge(
        directives, path=str(directives_path) if directives_path else ""
    )
    request = ActRequest(
        kind=kind,
        id=args.session_id,
        status=args.status,
        message=message,
        workspace=args.workspace,
        growing=args.growing,
        force=args.force,
        interrupt=args.interrupt,
        dry_run=args.dry_run,
        verdict=args.verdict,
        intent=args.intent,
    )
    result = act(request)

    log_path = Path(args.log) if args.log else None
    if log_path is None and directives_path:
        log_path = directives_path.parent / "act-log.jsonl"
    if log_path:
        append_act_log(log_path, request, result)

    pending_path = Path(args.pending) if args.pending else None
    if pending_path is None and directives_path and result.action == "needs_host_tool":
        pending_path = directives_path.parent / "PENDING_SEND.json"
    if pending_path:
        write_pending_send(pending_path, result, message)

    payload = result.to_dict()
    payload["message"] = message if args.json else None
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"{result.action}  who={result.who}  kind={result.kind}  "
            f"id={result.id or '-'}  backend={result.backend}  status={result.status or '-'}"
        )
        print(f"  reason={result.reason}")
        print(f"  payload={result.payload_summary or '-'}")
        if result.host_tool:
            print(f"  host_tool={result.host_tool}")
        if log_path:
            print(f"  log={log_path}")
        if pending_path and result.action == "needs_host_tool":
            print(f"  pending={pending_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
