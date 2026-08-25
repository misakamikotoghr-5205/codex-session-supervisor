#!/usr/bin/env python3
"""List coding-agent sessions read-only. Never writes session files."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import CLI_KINDS, TARGET_KINDS, list_sessions  # noqa: E402
from adapters.claude_code import claude_root  # noqa: E402
from adapters.codex import sessions_root as codex_root  # noqa: E402
from adapters.common import DEFAULT_GROWING_WINDOW, agent_data_roots  # noqa: E402
from adapters.cursor_cloud import cloud_dump_root  # noqa: E402
from adapters.cursor_local import cursor_project_roots  # noqa: E402
from adapters.grok_build import sessions_root as grok_root  # noqa: E402


def discovery_roots() -> dict[str, list[str]]:
    return {
        "codex-rollout": [str(codex_root())],
        "claude-project": [str(claude_root())],
        "cursor-local": [str(path) for path in cursor_project_roots()],
        "cursor-cloud": [str(cloud_dump_root())],
        "grok-build": [str(grok_root())],
        "grok-bot": [str(path) for path in agent_data_roots()],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="List Codex, Cursor, Claude Code, Grok Bot, and Grok Build sessions (read-only)."
    )
    parser.add_argument("--cwd-contains", default="", help="Hard filter by cwd, path, id, or intent")
    parser.add_argument(
        "--workspace",
        default="",
        help="Rank sessions that mention this worker workspace first. Does not drop others.",
    )
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--kind",
        action="append",
        dest="kinds",
        choices=list(CLI_KINDS) + [k for k in TARGET_KINDS if k not in CLI_KINDS],
        help="auto|codex|cursor-cloud|cursor-local|grok-bot|claude|grok-build. Repeatable. Default: auto.",
    )
    parser.add_argument(
        "--exclude-id",
        action="append",
        dest="exclude_ids",
        default=[],
        help="Skip this supervisor session id/path. Also reads SUPERVISOR_SELF_ID. sand-subagent-* is always skipped as a main.",
    )
    parser.add_argument(
        "--mains-only",
        action="store_true",
        help="Hide child/sub-rollout/subagent sessions",
    )
    parser.add_argument(
        "--growing-only",
        action="store_true",
        help="Only sessions whose transcript mtime is inside --growing-window",
    )
    parser.add_argument(
        "--growing-window",
        type=int,
        default=DEFAULT_GROWING_WINDOW,
        help="Seconds for the still-growing flag (default 180)",
    )
    args = parser.parse_args()
    os.environ["SUPERVISOR_GROWING_WINDOW"] = str(args.growing_window)

    kinds = args.kinds or ["auto"]
    if kinds == ["workspace-only"]:
        rows = []
    else:
        rows = list_sessions(
            kinds=kinds,
            cwd_contains=args.cwd_contains,
            limit=args.limit,
            exclude_ids=args.exclude_ids,
            mains_only=args.mains_only,
            growing_only=args.growing_only,
            workspace=args.workspace,
        )
    roots = discovery_roots()

    if args.json:
        print(
            json.dumps(
                {
                    "roots": roots,
                    "kinds": kinds,
                    "sessions": [row.to_dict() for row in rows],
                    "workspace_fallback": not rows,
                },
                indent=2,
            )
        )
        return 0

    print("discovery roots:")
    for kind, paths in roots.items():
        for path in paths:
            print(f"  {kind}: {path}")
    if not rows:
        print("no adapter sessions found; degrade to workspace-only and say so in TARGET.md")
        return 0
    for row in rows:
        flags = []
        if row.extra.get("growing"):
            flags.append("growing")
        if row.extra.get("child"):
            flags.append("child")
        if row.extra.get("running"):
            flags.append("running=do-not-hijack")
        flag = f"  {' '.join(flags)}" if flags else ""
        print(
            f"{row.mtime}  {row.kind}  {row.id}{flag}\n"
            f"  source={row.source or '-'} cwd={row.cwd or '-'}\n"
            f"  intent={row.first_user_intent or '-'}\n"
            f"  path={row.path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
