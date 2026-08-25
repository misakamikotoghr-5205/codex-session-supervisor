"""Grok Bot / Grok-style agent transcripts on disk.

Hengrui's machine layout (one discovery root, not the only one):
`/home/box/agent-data/agent-transcripts/<agentId>/*.jsonl`

Also checked when present:
- `$HOME/agent-data/agent-transcripts`
- `SUPERVISOR_GROK_AGENT_ROOTS` (os.pathsep-separated)

Files are parsed as Cursor-style JSONL when they have `role` + `message`
(the documented Cursor agent-transcript shape, which Grok Bot local
transcripts follow on this user's layout). Other JSONL is read only
through generic `role` / `type` / `content` fields — no invented schema.

If none of these roots exist, this adapter returns empty and the
supervisor uses workspace-only evidence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    coerce_text,
    collapse,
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
from .cursor_local import _assistant_text, _tools, _user_text


def grok_agent_roots() -> list[Path]:
    roots: list[Path] = []
    roots.extend(env_path_list("SUPERVISOR_GROK_AGENT_ROOTS"))
    home = fake_home() or home_dir()
    candidates = [
        Path("/home/box/agent-data/agent-transcripts"),
        home / "agent-data" / "agent-transcripts",
    ]
    for candidate in candidates:
        if candidate not in roots:
            roots.append(candidate)
    return roots


def _user_generic(rec: dict[str, Any]) -> str:
    cursor_text = _user_text(rec)
    if cursor_text:
        return cursor_text
    if rec.get("role") in {"user", "human"} or rec.get("type") in {"user", "user_message"}:
        return human_user_text(coerce_text(rec.get("content") or rec.get("message") or rec.get("text")))
    return ""


def _assistant_generic(rec: dict[str, Any]) -> str:
    cursor_text = _assistant_text(rec)
    if cursor_text:
        return cursor_text
    if rec.get("role") in {"assistant", "agent", "model"} or rec.get("type") in {
        "assistant",
        "agent_message",
    }:
        return coerce_text(rec.get("content") or rec.get("message") or rec.get("text"))
    return ""


def _extract_meta(path: Path) -> SessionRecord:
    agent_id = path.parent.name if path.parent.name else path.stem
    record = SessionRecord(
        kind="grok-agent",
        id=path.stem,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
        source="grok-agent",
        extra={"agent_id": agent_id},
    )
    for rec in first_jsonl_records(path, limit=80):
        if not record.first_user_intent:
            intent = _user_generic(rec)
            if intent:
                record.first_user_intent = intent
    return record


def list_grok_agent() -> list[SessionRecord]:
    files: list[Path] = []
    seen: set[str] = set()
    for root in grok_agent_roots():
        if not root.is_dir():
            continue
        for path in root.glob("**/*.jsonl"):
            if not path.is_file():
                continue
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            files.append(path)
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [_extract_meta(path) for path in files]


def summarize_grok_agent(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        if rec.get("type") == "turn_ended" and (rec.get("status") == "error" or rec.get("error")):
            errors.append(collapse(f"{rec.get('status', '')} {rec.get('error', '')}".strip(), 240))
        user = _user_generic(rec)
        if user:
            last_user = user
            events.append(collapse(user, 200))
        assistant = _assistant_generic(rec)
        if assistant:
            last_assistant = assistant
            events.append(collapse(assistant, 200))
        tools.extend(_tools(rec))
        name = rec.get("name") if rec.get("type") in {"tool_use", "function_call"} else ""
        if name:
            tools.append(str(name))
        if rec.get("error") or rec.get("is_error"):
            errors.append(collapse(str(rec.get("error") or rec.get("content") or rec), 240))
    return {
        "target": str(path),
        "kind": "grok-agent",
        "event_count": count,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
    }
