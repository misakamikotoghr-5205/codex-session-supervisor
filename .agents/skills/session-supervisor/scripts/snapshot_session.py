#!/usr/bin/env python3
"""Read-only snapshot of a session transcript or a workspace fallback."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import TARGET_KINDS, detect_kind, git_fingerprint, snapshot_summary  # noqa: E402


def render(md: dict) -> str:
    lines = [
        f"# Snapshot {md['utc']}",
        "",
        f"- target: {md['target']}",
        f"- kind: {md.get('kind') or 'workspace-only'}",
        f"- workspace: {md['workspace']}",
        f"- git_head: {md['git']['head'] or '-'}",
        f"- last_commit: {md['git']['last_commit'] or '-'}",
    ]
    if md.get("running"):
        lines.append("- running: yes (observe only; do not hijack)")
    if md.get("status"):
        lines.append(f"- status: {md['status']}")
    if md.get("note"):
        lines += ["", md["note"], ""]
    else:
        lines.append("")
    lines += [
        "## Last user intent",
        "",
        md.get("last_user") or "_none_",
        "",
        "## Last assistant text",
        "",
        md.get("last_assistant") or "_none_",
        "",
        "## Recent tools",
        "",
    ]
    tools = md.get("recent_tools") or []
    lines.append(", ".join(tools) if tools else "_none_")
    lines += ["", "## Errors", ""]
    errors = md.get("errors") or []
    if errors:
        lines.extend(f"- {e}" for e in errors)
    else:
        lines.append("_none_")
    lines += ["", "## Git status", "", "```", md["git"]["status"] or "(clean or not a git repo)", "```", ""]
    lines += ["## Diff stat", "", "```", md["git"]["diffstat"] or "(none)", "```", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only snapshot of a session.")
    parser.add_argument("--rollout", help="Deprecated alias for --path (Codex rollout JSONL)")
    parser.add_argument("--path", help="Transcript file, session directory, or cloud dump")
    parser.add_argument(
        "--kind",
        default="auto",
        choices=["auto", *TARGET_KINDS],
        help="Adapter kind. auto sniffs the path.",
    )
    parser.add_argument("--workspace", default=".", help="Git workspace to fingerprint")
    parser.add_argument("--out", help="Write markdown to this path")
    parser.add_argument("--tail", type=int, default=12)
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    target_path = args.path or args.rollout
    path = Path(target_path) if target_path else None
    kind = args.kind
    if kind == "auto":
        if path is None:
            kind = "workspace-only"
        else:
            kind = detect_kind(path)
            if args.rollout and kind == "workspace-only":
                kind = "codex-rollout"

    if path is not None and kind != "workspace-only" and not path.exists():
        raise SystemExit(f"session path not found: {path}")

    summary = {
        "utc": utc,
        "target": str(path) if path else "workspace-only",
        "kind": kind,
        "workspace": str(workspace),
        "git": git_fingerprint(workspace),
        "last_user": "",
        "last_assistant": "",
        "recent_tools": [],
        "errors": [],
    }
    summary.update(snapshot_summary(path, kind, args.tail))
    summary["utc"] = utc
    summary["workspace"] = str(workspace)
    summary["git"] = git_fingerprint(workspace)
    if path is not None:
        summary["target"] = str(path)

    text = render(summary)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(str(out))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
