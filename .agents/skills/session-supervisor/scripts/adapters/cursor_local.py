"""Cursor local agent transcripts.

Standard Cursor IDE layout (forum + parsers):
`~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl`

Also one extra root used by Cursor / Grok Bot on this user's machines:
`/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl`
That tree is shared with `grok-bot`. On an `auto` listing, agent-data
files are classified as grok-bot so the same path is not emitted twice.
`--kind cursor-local` still includes agent-data.

Lines: `{role, message.content[text|tool_use|tool_result]}` plus `turn_ended`.
Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*` as mains.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    agent_data_roots,
    apply_listing_flags,
    env_path,
    env_path_list,
    extract_cwd_from_record,
    fake_home,
    file_bytes,
    first_jsonl_records,
    home_dir,
    is_excluded_session_id,
    is_readable,
    iso_mtime,
    role_message_user_text,
    summarize_role_message_jsonl,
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
    try:
        if root.name == "agent-transcripts":
            return [
                path
                for path in list(root.glob("*/*.jsonl")) + list(root.glob("*.jsonl"))
                if path.is_file()
            ]
        files = [path for path in root.glob("**/agent-transcripts/**/*.jsonl") if path.is_file()]
        files.extend(path for path in root.glob("**/agent-transcripts/**/*.txt") if path.is_file())
        return files
    except OSError:
        return []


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


def find_cursor_local(session_id: str) -> SessionRecord | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    roots = list(cursor_project_roots()) + agent_data_roots()
    for root in roots:
        if not root.is_dir():
            continue
        try:
            matches = list(root.glob(f"**/{sid}/{sid}.jsonl")) + list(root.glob(f"**/{sid}.jsonl"))
        except OSError:
            continue
        for cand in matches:
            if cand.is_file():
                rec = _extract_meta(cand)
                if rec:
                    return rec
    return None


def list_cursor_local(include_agent_data: bool = True) -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    roots = list(cursor_project_roots())
    if include_agent_data:
        roots.extend(agent_data_roots())
    for root in roots:
        for path in _transcript_files(root):
            try:
                key = str(path.resolve()) if path.exists() else str(path)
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


def summarize_cursor_local(path: Path, tail: int) -> dict[str, Any]:
    return summarize_role_message_jsonl(path, "cursor-local", tail)
