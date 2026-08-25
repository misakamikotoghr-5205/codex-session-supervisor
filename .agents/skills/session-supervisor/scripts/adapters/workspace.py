"""Workspace-only fallback. No transcript; git/working-tree evidence only."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def summarize_workspace(tail: int) -> dict[str, Any]:
    _ = tail
    return {
        "target": "workspace-only",
        "kind": "workspace-only",
        "event_count": 0,
        "last_user": "",
        "last_assistant": "",
        "recent_events": [],
        "recent_tools": [],
        "errors": [],
        "files_touched": [],
        "bytes": 0,
        "note": "No transcript adapter matched. Supervise from git, tests, and progress files. Say so in TARGET.md.",
    }
