#!/usr/bin/env python3
"""Read-only snapshot of a session transcript or a workspace fallback."""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import (  # noqa: E402
    CLI_KINDS,
    TARGET_KINDS,
    compute_fingerprint,
    detect_kind,
    find_session,
    git_fingerprint,
    git_status_files,
    resolve_kind,
    snapshot_summary,
    unique_keep_order,
)
from adapters.common import file_bytes  # noqa: E402


def _parse_prev(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    fields = {}
    for key in ("event_count", "bytes", "git_head", "fingerprint"):
        match = re.search(rf"-\s*{key}:\s*(\S+)", text)
        if match:
            fields[key] = match.group(1)
    return fields


def _find_prev(out: Path | None, explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    if not out:
        return None
    folder = out.parent
    if folder.name != "snapshots" or not folder.is_dir():
        return None
    prev = sorted(
        [p for p in folder.glob("*.md") if p.resolve() != out.resolve()],
        key=lambda p: p.name,
    )
    return prev[-1] if prev else None


def render(md: dict) -> str:
    files = md.get("files_touched") or []
    lines = [
        f"# Snapshot {md['utc']}",
        "",
        f"- target: {md['target']}",
        f"- id: {md.get('id') or '-'}",
        f"- kind: {md.get('kind') or 'workspace-only'}",
        f"- workspace: {md['workspace']}",
        f"- git_head: {md['git']['head'] or '-'}",
        f"- last_commit: {md['git']['last_commit'] or '-'}",
        f"- fingerprint: {md.get('fingerprint') or '-'}",
        f"- event_count: {md.get('event_count', 0)}",
        f"- bytes: {md.get('bytes', 0)}",
        f"- grew: {md.get('grew') or 'unknown'}",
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
    lines += ["", "## Files touched", ""]
    if files:
        lines.extend(f"- {path}" for path in files)
    else:
        lines.append("_none_")
    git_status = md["git"]["status"]
    if not md["git"].get("is_git"):
        git_status = "not a git repo — persist under .supervisor/<run-id>/ only"
    lines += ["", "## Git status", "", "```", git_status, "```", ""]
    lines += ["## Diff stat", "", "```", md["git"]["diffstat"] or "(none)", "```", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only snapshot of a session.")
    parser.add_argument("--rollout", help="Deprecated alias for --path (Codex rollout JSONL)")
    parser.add_argument("--path", help="Transcript file, session directory, or cloud dump")
    parser.add_argument("--id", dest="session_id", help="Session id to resolve via list_sessions")
    parser.add_argument(
        "--kind",
        default="auto",
        choices=sorted(set(["auto", *CLI_KINDS, *TARGET_KINDS])),
        help="Adapter kind. auto sniffs the path. Aliases: codex, claude, grok-bot.",
    )
    parser.add_argument("--workspace", default=".", help="Git workspace to fingerprint")
    parser.add_argument("--out", help="Write markdown to this path")
    parser.add_argument("--prev", help="Previous snapshot markdown for the grew: signal")
    parser.add_argument("--file-index", help="FILE_INDEX.md to include in the fingerprint")
    parser.add_argument("--progress", help="progress.md tail to include in the fingerprint")
    parser.add_argument("--tail", type=int, default=12)
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    target_path = args.path or args.rollout
    path = Path(target_path) if target_path else None
    kind = args.kind
    session_id = args.session_id or ""

    if path is None and session_id:
        found = find_session(session_id, kinds=None if kind == "auto" else [kind])
        if found:
            path = Path(found.path)
            session_id = found.id
            if kind == "auto":
                kind = found.kind
        else:
            raise SystemExit(f"session id not found: {session_id}")

    if kind == "auto":
        if path is None:
            kind = "workspace-only"
        else:
            kind = detect_kind(path)
            if args.rollout and kind == "workspace-only":
                kind = "codex-rollout"
    elif kind != "auto":
        kind = resolve_kind(kind)

    note_missing = ""
    if path is not None and kind != "workspace-only" and not path.exists():
        kind = "workspace-only"
        note_missing = f"Session path not found: {path}. Degrading to workspace-only."

    summary = snapshot_summary(path, kind, args.tail, workspace=workspace)
    if note_missing:
        summary["note"] = f"{note_missing} {summary.get('note') or ''}".strip()
    git = git_fingerprint(workspace)
    files = unique_keep_order(list(summary.get("files_touched") or []) + git_status_files(workspace))
    fp = compute_fingerprint(
        workspace,
        file_index=Path(args.file_index) if args.file_index else None,
        progress=Path(args.progress) if args.progress else None,
        transcript=path if path and path.is_file() else None,
        errors=summary.get("errors") or [],
    )
    out = Path(args.out) if args.out else None
    prev = _find_prev(out, args.prev)
    grew = "unknown"
    if prev:
        old = _parse_prev(prev)
        try:
            grew = (
                "yes"
                if int(summary.get("event_count") or 0) > int(old.get("event_count") or 0)
                or int(summary.get("bytes") or file_bytes(path) if path else 0)
                > int(old.get("bytes") or 0)
                or (git["head"] and old.get("git_head") and git["head"] != old.get("git_head"))
                else "no"
            )
        except ValueError:
            grew = "unknown"

    payload = {
        "utc": utc,
        "target": str(path) if path else "workspace-only",
        "id": session_id or (path.stem if path else ""),
        "kind": summary.get("kind") or kind,
        "workspace": str(workspace),
        "git": git,
        "fingerprint": fp["fingerprint"],
        "event_count": summary.get("event_count") or 0,
        "bytes": summary.get("bytes") or (file_bytes(path) if path else 0),
        "grew": grew,
        "last_user": summary.get("last_user") or "",
        "last_assistant": summary.get("last_assistant") or "",
        "recent_tools": summary.get("recent_tools") or [],
        "errors": summary.get("errors") or [],
        "files_touched": files,
        "note": summary.get("note") or "",
        "running": summary.get("running"),
        "status": summary.get("status") or "",
    }

    text = render(payload)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(str(out))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
