"""Workspace-only fallback when no transcript is reachable or readable."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    collapse,
    file_bytes,
    is_git_repo,
    recent_workspace_files,
    unique_keep_order,
    workspace_progress_text,
)


def summarize_workspace(tail: int, workspace: Path | None = None) -> dict[str, Any]:
    files = recent_workspace_files(workspace, limit=40) if workspace else []
    progress = workspace_progress_text(workspace, tail)
    gitty = is_git_repo(workspace) if workspace else False
    note = (
        "No transcript adapter matched, or the transcript is unreadable. "
        "Supervise from working-tree files and progress notes. Say so in TARGET.md."
    )
    if workspace and not gitty:
        note += (
            f" Workspace {workspace} is not a git repo; persist only under "
            ".supervisor/<run-id>/. Do not require cursor/session-supervisor-<run-id>."
        )
    return {
        "target": str(workspace) if workspace else "workspace-only",
        "kind": "workspace-only",
        "event_count": len(files),
        "bytes": sum(file_bytes(path) for path in files),
        "last_user": "",
        "last_assistant": collapse(progress, 400),
        "recent_events": [collapse(progress, 200)] if progress else [],
        "recent_tools": [],
        "errors": [],
        "files_touched": unique_keep_order(str(path) for path in files)[:40],
        "note": note,
    }
