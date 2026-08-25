"""Load the entire main-session history. Not a tail snapshot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import (
    collapse,
    detect_kind,
    file_bytes,
    is_readable,
    iter_jsonl,
    redact,
    role_message_assistant_text,
    role_message_tools,
    role_message_user_text,
    tool_result_errors,
    workspace_progress_text,
)

CHUNK_EVENTS = 200
MD_SUFFIXES = {".md", ".markdown"}
SESSION_FILES = {
    "summary.json",
    "chat_history.jsonl",
    "events.jsonl",
    "updates.jsonl",
    "transcript.json",
    "index.json",
}


def _event_from_record(rec: dict[str, Any], index: int, source: str) -> dict[str, Any] | None:
    user = role_message_user_text(rec)
    assistant = role_message_assistant_text(rec)
    tools = role_message_tools(rec)
    errors = tool_result_errors(rec)
    if rec.get("type") == "event_msg" and isinstance(rec.get("payload"), dict):
        payload = rec["payload"]
        if payload.get("type") == "user_message" and not user:
            user = collapse(str(payload.get("message") or ""), 400)
    if not user and not assistant and not tools and not errors:
        if rec.get("type") in {"session_meta", "turn_ended"}:
            return {
                "index": index,
                "source": source,
                "role": rec.get("type") or "meta",
                "text": collapse(redact(json.dumps(rec.get("payload") or rec.get("type") or "")), 200),
                "tools": [],
                "errors": [],
            }
        return None
    role = "user" if user else "assistant" if assistant else "tool"
    return {
        "index": index,
        "source": source,
        "role": role,
        "text": redact(user or assistant or ""),
        "tools": tools,
        "errors": [redact(e) for e in errors],
    }


def _iter_session_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    found: list[Path] = []
    if not root.is_dir():
        return found
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix == ".jsonl" or path.name in SESSION_FILES or path.suffix in MD_SUFFIXES:
            found.append(path)
    return found


def load_full_history(
    path: Path | None,
    workspace: Path | None = None,
    chunk_events: int = CHUNK_EVENTS,
) -> dict[str, Any]:
    """Read every reachable transcript/md in the session folder. Chunk if huge."""
    events: list[dict[str, Any]] = []
    sources: list[str] = []
    notes: list[str] = []
    existing_md: list[str] = []
    kind = "workspace-only"
    if path is not None:
        kind = detect_kind(path)
        files = _iter_session_files(path)
        if not files and path.exists():
            files = [path]
        for file in files:
            sources.append(str(file))
            if not is_readable(file):
                notes.append(f"unreadable: {file}")
                continue
            if file.suffix in MD_SUFFIXES:
                existing_md.append(str(file))
                text = redact(file.read_text(encoding="utf-8", errors="replace"))
                events.append(
                    {
                        "index": len(events),
                        "source": str(file),
                        "role": "md",
                        "text": collapse(text, 2000),
                        "tools": [],
                        "errors": [],
                    }
                )
                continue
            if file.suffix == ".json" or file.name.endswith(".json"):
                raw = file.read_text(encoding="utf-8", errors="replace")
                events.append(
                    {
                        "index": len(events),
                        "source": str(file),
                        "role": "json",
                        "text": collapse(redact(raw), 2000),
                        "tools": [],
                        "errors": [],
                    }
                )
                continue
            for rec in iter_jsonl(file):
                ev = _event_from_record(rec, len(events), str(file))
                if ev:
                    events.append(ev)
    if workspace is not None:
        progress = workspace_progress_text(workspace)
        if progress:
            events.append(
                {
                    "index": len(events),
                    "source": str(workspace),
                    "role": "progress",
                    "text": collapse(redact(progress), 2000),
                    "tools": [],
                    "errors": [],
                }
            )
    chunks: list[dict[str, Any]] = []
    size = max(1, chunk_events)
    for start in range(0, len(events), size):
        piece = events[start : start + size]
        chunks.append(
            {
                "start": start,
                "end": start + len(piece) - 1,
                "event_count": len(piece),
                "users": sum(1 for e in piece if e["role"] == "user"),
                "errors": sum(len(e.get("errors") or []) for e in piece),
            }
        )
    return {
        "kind": kind,
        "target": str(path) if path else "",
        "complete": True,
        "event_count": len(events),
        "bytes": file_bytes(path) if path and path.is_file() else 0,
        "sources": sources,
        "existing_md": existing_md,
        "notes": notes,
        "events": events,
        "chunks": chunks,
        "chunked": len(chunks) > 1,
    }
