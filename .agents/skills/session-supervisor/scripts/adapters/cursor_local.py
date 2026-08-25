"""Cursor local agent transcripts.

Standard Cursor IDE layout (forum + parsers):
`~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl`

Also one extra root used by Cursor / Grok Bot on this user's machines:
`/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl`
That tree is shared with `grok-bot`. On an `auto` listing, agent-data
files are classified as grok-bot so the same path is not emitted twice.
`--kind cursor-local` still includes agent-data.

Lines: `{"role":"user"|"assistant","message":{"content":[...]}}`
plus `{"type":"turn_ended",...}`. Skip `[SAND_HIDDEN_PROMPT]`.
Exclude `sand-subagent-*` as mains.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    agent_data_roots,
    apply_listing_flags,
    collapse,
    env_path,
    env_path_list,
    fake_home,
    file_bytes,
    files_from_tool_record,
    first_jsonl_records,
    home_dir,
    is_excluded_session_id,
    iso_mtime,
    iter_jsonl,
    role_message_assistant_text,
    role_message_tools,
    role_message_user_text,
    trim_list,
    unique_keep_order,
)


def cursor_project_roots() -> list[Path]:
    roots: list[Path] = []
    override = env_path("CURSOR_PROJECTS_DIR")
    if override:
        roots.append(override)
    else:
        roots.append((fake_home() or home_dir()) / ".cursor" / "projects")
    roots.extend(env_path_list("SUPERVISOR_CURSOR_TRANSCRIPT_ROOTS"))
    return roots


def _transcript_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    files: list[Path] = []
    if root.name == "agent-transcripts":
        files.extend(p for p in root.glob("*/*.jsonl") if p.is_file())
        files.extend(p for p in root.glob("*.jsonl") if p.is_file())
        return files
    files.extend(p for p in root.glob("**/agent-transcripts/**/*.jsonl") if p.is_file())
    files.extend(p for p in root.glob("**/agent-transcripts/**/*.txt") if p.is_file())
    return files


def _session_id(path: Path) -> str:
    if path.parent.name and path.parent.name == path.stem:
        return path.parent.name
    return path.stem


def _extract_meta(path: Path) -> SessionRecord | None:
    session_id = _session_id(path)
    if is_excluded_session_id(session_id) or is_excluded_session_id(path.parent.name):
        return None
    record = SessionRecord(
        kind="cursor-local",
        id=session_id,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
        source="cursor-local",
    )
    for rec in first_jsonl_records(path, limit=80):
        if not record.first_user_intent:
            intent = role_message_user_text(rec)
            if intent:
                record.first_user_intent = intent
    return apply_listing_flags(record, path)


def list_cursor_local(include_agent_data: bool = True) -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    roots = list(cursor_project_roots())
    if include_agent_data:
        roots.extend(agent_data_roots())
    for root in roots:
        for path in _transcript_files(root):
            key = str(path.resolve()) if path.exists() else str(path)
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


def summarize_cursor_local(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        if rec.get("type") == "turn_ended":
            status = rec.get("status") or ""
            err = rec.get("error") or ""
            if status == "error" or err:
                errors.append(collapse(f"{status} {err}".strip(), 240))
            continue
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
    return {
        "target": str(path),
        "kind": "cursor-local",
        "event_count": count,
        "bytes": file_bytes(path),
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
    }
