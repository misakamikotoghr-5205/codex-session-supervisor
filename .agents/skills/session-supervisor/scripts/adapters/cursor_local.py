"""Cursor local / IDE agent transcripts.

Cited layout (Cursor forum + community parsers):
`~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl`

Lines are typically:
`{"role":"user"|"assistant","message":{"content":[...]}}`
plus `{"type":"turn_ended","status":...}` markers.

This is one discovery root among others. Extra roots come from
`SUPERVISOR_CURSOR_TRANSCRIPT_ROOTS` (os.pathsep-separated). The
`/home/box/agent-data/agent-transcripts` layout is handled by the
grok-agent adapter, not hardcoded here as the only Cursor path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    coerce_text,
    collapse,
    env_path,
    env_path_list,
    fake_home,
    file_bytes,
    first_jsonl_records,
    home_dir,
    human_user_text,
    iso_mtime,
    iter_jsonl,
    trim_list,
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
        files.extend(p for p in root.glob("**/*.jsonl") if p.is_file())
        files.extend(p for p in root.glob("**/*.txt") if p.is_file())
        return files
    files.extend(p for p in root.glob("**/agent-transcripts/**/*.jsonl") if p.is_file())
    files.extend(p for p in root.glob("**/agent-transcripts/**/*.txt") if p.is_file())
    return files


def _project_slug(path: Path) -> str:
    parts = list(path.parts)
    if "agent-transcripts" in parts:
        idx = parts.index("agent-transcripts")
        if idx > 0:
            return parts[idx - 1]
    return ""


def _user_text(rec: dict[str, Any]) -> str:
    if rec.get("role") not in {"user", "human"}:
        return ""
    message = rec.get("message")
    text = coerce_text(message if message is not None else rec.get("content"))
    return human_user_text(text)


def _assistant_text(rec: dict[str, Any]) -> str:
    if rec.get("role") not in {"assistant", "model"}:
        return ""
    message = rec.get("message")
    return coerce_text(message if message is not None else rec.get("content"))


def _tools(rec: dict[str, Any]) -> list[str]:
    names: list[str] = []
    message = rec.get("message")
    content = message.get("content") if isinstance(message, dict) else rec.get("content")
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name"):
                names.append(str(part["name"]))
    return names


def _extract_meta(path: Path) -> SessionRecord:
    session_id = path.stem
    if path.parent.name and path.parent.name == path.stem:
        session_id = path.parent.name
    record = SessionRecord(
        kind="cursor-local",
        id=session_id,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
        source="cursor-local",
    )
    slug = _project_slug(path)
    if slug:
        record.extra["project_slug"] = slug
    for rec in first_jsonl_records(path, limit=80):
        if not record.first_user_intent:
            intent = _user_text(rec)
            if intent:
                record.first_user_intent = intent
    return record


def list_cursor_local() -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    for root in cursor_project_roots():
        for path in _transcript_files(root):
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            files.append(path)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [_extract_meta(path) for path in files]


def summarize_cursor_local(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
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
        user = _user_text(rec)
        if user:
            last_user = user
            events.append(collapse(user, 200))
        assistant = _assistant_text(rec)
        if assistant:
            last_assistant = assistant
            events.append(collapse(assistant, 200))
        tools.extend(_tools(rec))
    return {
        "target": str(path),
        "kind": "cursor-local",
        "event_count": count,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
    }
