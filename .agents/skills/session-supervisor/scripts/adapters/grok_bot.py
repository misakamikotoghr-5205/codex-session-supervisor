"""Grok Bot / Cursor-box agent transcripts.

Verified extra layout (one root among others, not the only Cursor path):
`/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl`

JSONL shape confirmed on a live Grok Bot drill:
`{role, message.content[text|tool_use|tool_result]}`.
Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*` as mains.

If these roots are absent or unreadable, this adapter returns empty
and the caller should use `workspace-only`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    agent_data_roots,
    apply_listing_flags,
    extract_cwd_from_record,
    file_bytes,
    first_jsonl_records,
    is_excluded_session_id,
    is_readable,
    iso_mtime,
    role_message_user_text,
    summarize_role_message_jsonl,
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
    if not is_readable(path):
        record.extra["unreadable"] = True
        return apply_listing_flags(record, path)
    for rec in first_jsonl_records(path, limit=80):
        if not record.cwd:
            cwd = extract_cwd_from_record(rec)
            if cwd:
                record.cwd = cwd
        if not record.first_user_intent:
            intent = role_message_user_text(rec)
            if intent:
                record.first_user_intent = intent
    return apply_listing_flags(record, path)


def find_grok_bot(session_id: str) -> SessionRecord | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    for root in grok_bot_roots():
        for cand in (root / sid / f"{sid}.jsonl", root / f"{sid}.jsonl"):
            if cand.is_file():
                rec = _extract_meta(cand)
                if rec:
                    return rec
    return None


def list_grok_bot() -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    for root in grok_bot_roots():
        if not root.is_dir():
            continue
        try:
            matches = list(root.glob("*/*.jsonl")) + list(root.glob("*.jsonl"))
        except OSError:
            continue
        for path in matches:
            if not path.is_file():
                continue
            try:
                key = str(path.resolve())
            except OSError:
                key = str(path)
            if key in seen:
                continue
            seen.add(key)
            files.append(path)
    files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    rows: list[SessionRecord] = []
    for path in files:
        rec = _extract_meta(path)
        if rec:
            rows.append(rec)
    return rows


def summarize_grok_bot(path: Path, tail: int) -> dict[str, Any]:
    return summarize_role_message_jsonl(path, "grok-bot", tail)
