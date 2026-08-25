"""Grok Bot / Cursor-box agent transcripts.

Verified extra layout (one root among others, not the only Cursor path):
`/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl`

Same JSONL shape as Cursor local: `{role, message.content[]}`.
Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*` as mains.

If these roots are absent, this adapter returns empty.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    agent_data_roots,
    apply_listing_flags,
    collapse,
    file_bytes,
    files_from_tool_record,
    first_jsonl_records,
    is_excluded_session_id,
    iso_mtime,
    iter_jsonl,
    role_message_assistant_text,
    role_message_tools,
    role_message_user_text,
    trim_list,
    unique_keep_order,
)


def grok_bot_roots() -> list[Path]:
    return agent_data_roots()


def _session_id(path: Path) -> str:
    if path.parent.name and path.parent.name == path.stem:
        return path.parent.name
    return path.stem


def _extract_meta(path: Path) -> SessionRecord | None:
    session_id = _session_id(path)
    if is_excluded_session_id(session_id) or is_excluded_session_id(path.parent.name):
        return None
    record = SessionRecord(
        kind="grok-bot",
        id=session_id,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
        source="grok-bot",
        extra={"agent_id": path.parent.name},
    )
    for rec in first_jsonl_records(path, limit=80):
        if not record.first_user_intent:
            intent = role_message_user_text(rec)
            if intent:
                record.first_user_intent = intent
    return apply_listing_flags(record, path)


def list_grok_bot() -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    for root in grok_bot_roots():
        if not root.is_dir():
            continue
        for path in list(root.glob("*/*.jsonl")) + list(root.glob("*.jsonl")):
            if not path.is_file():
                continue
            key = str(path.resolve())
            if key in seen:
                continue
            seen.add(key)
            files.append(path)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    rows: list[SessionRecord] = []
    for path in files:
        rec = _extract_meta(path)
        if rec:
            rows.append(rec)
    return rows


def summarize_grok_bot(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        if rec.get("type") == "turn_ended" and (rec.get("status") == "error" or rec.get("error")):
            errors.append(collapse(f"{rec.get('status', '')} {rec.get('error', '')}".strip(), 240))
        user = role_message_user_text(rec)
        if user:
            last_user = user
            events.append(collapse(user, 200))
        assistant = role_message_assistant_text(rec)
        if assistant:
            last_assistant = assistant
            events.append(collapse(assistant, 200))
        tools.extend(role_message_tools(rec))
        files.extend(files_from_tool_record(rec))
        if rec.get("error") or rec.get("is_error"):
            errors.append(collapse(str(rec.get("error") or rec.get("content") or rec), 240))
    return {
        "target": str(path),
        "kind": "grok-bot",
        "event_count": count,
        "bytes": file_bytes(path),
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
    }
