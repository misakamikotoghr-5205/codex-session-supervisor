#!/usr/bin/env python3
"""List coding-agent sessions read-only. Never writes session files."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import TARGET_KINDS, list_sessions  # noqa: E402
from adapters.claude_code import claude_root  # noqa: E402
from adapters.codex import sessions_root as codex_root  # noqa: E402
from adapters.cursor_cloud import cloud_dump_root  # noqa: E402
from adapters.cursor_local import cursor_project_roots  # noqa: E402
from adapters.grok_agent import grok_agent_roots  # noqa: E402
from adapters.grok_build import sessions_root as grok_root  # noqa: E402


def discovery_roots() -> dict[str, list[str]]:
    return {
        "codex-rollout": [str(codex_root())],
        "claude-code": [str(claude_root())],
        "cursor-local": [str(path) for path in cursor_project_roots()],
        "cursor-cloud": [str(cloud_dump_root())],
        "grok-build": [str(grok_root())],
        "grok-agent": [str(path) for path in grok_agent_roots()],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="List Codex, Cursor, Claude Code, and Grok sessions (read-only)."
    )
    parser.add_argument("--cwd-contains", default="", help="Filter by cwd, path, id, or intent")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--kind",
        action="append",
        dest="kinds",
        choices=list(TARGET_KINDS),
        help="Repeatable. Default: every implemented adapter except workspace-only.",
    )
    parser.add_argument(
        "--exclude-id",
        action="append",
        dest="exclude_ids",
        default=[],
        help="Skip this supervisor session id/path",
    )
    args = parser.parse_args()

    kinds = args.kinds
    if kinds == ["workspace-only"]:
        rows = []
    else:
        rows = list_sessions(
            kinds=kinds,
            cwd_contains=args.cwd_contains,
            limit=args.limit,
            exclude_ids=args.exclude_ids,
        )
    roots = discovery_roots()

    if args.json:
        print(
            json.dumps(
                {
                    "roots": roots,
                    "kinds": kinds or [k for k in TARGET_KINDS if k != "workspace-only"],
                    "sessions": [row.to_dict() for row in rows],
                    "workspace_fallback": not rows,
                },
                indent=2,
            )
        )
        return 0

    print("discovery roots:")
    for kind, paths in roots.items():
        if kinds and kind not in kinds:
            continue
        for path in paths:
            print(f"  {kind}: {path}")
    if not rows:
        print("no adapter sessions found; degrade to workspace-only and say so in TARGET.md")
        return 0
    for row in rows:
        running = " running=do-not-hijack" if row.extra.get("running") else ""
        print(
            f"{row.mtime}  {row.kind}  {row.id}{running}\n"
            f"  source={row.source or '-'} cwd={row.cwd or '-'}\n"
            f"  intent={row.first_user_intent or '-'}\n"
            f"  path={row.path}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
