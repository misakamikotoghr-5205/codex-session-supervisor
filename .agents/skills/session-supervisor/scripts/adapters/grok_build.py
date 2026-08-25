"""Official Grok Build CLI sessions.

Public docs (https://docs.x.ai/llms.txt, GROK_HOME in settings reference):
sessions live under `~/.grok/sessions/` or `$GROK_HOME/sessions`, keyed by
working directory.

Per-session files cited from xai-org/grok-build user-guide 17-sessions and
independent parsers (txcript): a session directory containing
`summary.json` plus `updates.jsonl` (authoritative ACP stream) and/or
`chat_history.jsonl`.

This adapter discovers those cited files only. It does not invent other
Grok filenames. If the tree is missing, listing returns empty and the
supervisor falls back to workspace-only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .common import (
    SessionRecord,
    coerce_text,
    collapse,
    env_path,
    fake_home,
    file_bytes,
    home_dir,
    iso_mtime,
    iter_jsonl,
    load_json,
    trim_list,
)


def grok_home() -> Path:
    override = env_path("GROK_HOME")
    if override:
        return override
    return (fake_home() or home_dir()) / ".grok"


def sessions_root() -> Path:
    return grok_home() / "sessions"


def _decode_cwd(encoded: str) -> str:
    if not encoded:
        return ""
    if "%" in encoded:
        return unquote(encoded)
    return ""


def _summary_fields(summary: Any) -> dict[str, Any]:
    if not isinstance(summary, dict):
        return {}
    info = summary.get("info") if isinstance(summary.get("info"), dict) else {}
    return {
        "id": info.get("id") or summary.get("id") or summary.get("session_id") or "",
        "cwd": info.get("cwd") or summary.get("cwd") or "",
        "title": summary.get("generated_title")
        or summary.get("title")
        or info.get("generated_title")
        or "",
        "created_at": summary.get("created_at") or info.get("created_at") or "",
        "parent": summary.get("parent_session_id") or info.get("parent_session_id") or "",
    }


def _session_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    dirs: list[Path] = []
    for summary in root.glob("**/summary.json"):
        parent = summary.parent
        if (parent / "updates.jsonl").is_file() or (parent / "chat_history.jsonl").is_file():
            dirs.append(parent)
    return dirs


def _update_kind(rec: dict[str, Any]) -> str:
    params = rec.get("params") if isinstance(rec.get("params"), dict) else {}
    update = params.get("update") if isinstance(params.get("update"), dict) else rec.get("update")
    if isinstance(update, dict):
        return str(update.get("sessionUpdate") or update.get("session_update") or "")
    return str(rec.get("sessionUpdate") or rec.get("session_update") or rec.get("method") or "")


def _update_payload(rec: dict[str, Any]) -> dict[str, Any]:
    params = rec.get("params") if isinstance(rec.get("params"), dict) else {}
    update = params.get("update") if isinstance(params.get("update"), dict) else rec.get("update")
    return update if isinstance(update, dict) else rec


def _record_text(rec: dict[str, Any]) -> str:
    payload = _update_payload(rec)
    for key in ("content", "text", "message", "chunk"):
        if key in payload:
            text = coerce_text(payload.get(key))
            if text:
                return text
    if rec.get("role") and rec.get("content") is not None:
        return coerce_text(rec.get("content"))
    return coerce_text(payload.get("title"))


def _is_user(rec: dict[str, Any]) -> bool:
    kind = _update_kind(rec).lower()
    if "user_message" in kind or kind in {"user", "prompt"}:
        return True
    return rec.get("role") in {"user", "human"}


def _is_assistant(rec: dict[str, Any]) -> bool:
    kind = _update_kind(rec).lower()
    if "agent_message" in kind or "assistant" in kind:
        return True
    return rec.get("role") in {"assistant", "agent", "model"}


def _is_tool(rec: dict[str, Any]) -> str:
    kind = _update_kind(rec).lower()
    payload = _update_payload(rec)
    if "tool_call" in kind or kind in {"tool", "tool_use"}:
        return str(payload.get("title") or payload.get("kind") or payload.get("name") or "tool")
    if rec.get("name") and rec.get("type") in {"tool_use", "function_call"}:
        return str(rec["name"])
    return ""


def _iter_session_records(session_dir: Path):
    updates = session_dir / "updates.jsonl"
    history = session_dir / "chat_history.jsonl"
    if updates.is_file():
        yield from iter_jsonl(updates)
    elif history.is_file():
        yield from iter_jsonl(history)


def _extract_meta(session_dir: Path) -> SessionRecord:
    summary = _summary_fields(load_json(session_dir / "summary.json"))
    marker = session_dir / "updates.jsonl"
    if not marker.is_file():
        marker = session_dir / "chat_history.jsonl"
    if not marker.is_file():
        marker = session_dir / "summary.json"
    record = SessionRecord(
        kind="grok-build",
        id=str(summary.get("id") or session_dir.name),
        path=str(session_dir),
        mtime=iso_mtime(marker),
        bytes=file_bytes(session_dir / "updates.jsonl") + file_bytes(session_dir / "chat_history.jsonl"),
        cwd=str(summary.get("cwd") or _decode_cwd(session_dir.parent.name)),
        source="grok-build",
        parent_thread_id=str(summary.get("parent") or ""),
        first_user_intent=collapse(str(summary.get("title") or ""), 240),
        extra={"created_at": summary.get("created_at") or ""},
    )
    if not record.first_user_intent:
        for rec in _iter_session_records(session_dir):
            if _is_user(rec):
                text = _record_text(rec)
                if text:
                    record.first_user_intent = collapse(text, 240)
                    break
    return record


def list_grok_build() -> list[SessionRecord]:
    root = sessions_root()
    rows = [_extract_meta(path) for path in _session_dirs(root)]
    rows.sort(key=lambda r: r.mtime, reverse=True)
    return rows


def summarize_grok_build(path: Path, tail: int) -> dict[str, Any]:
    session_dir = path if path.is_dir() else path.parent
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in _iter_session_records(session_dir):
        count += 1
        text = _record_text(rec)
        kind = _update_kind(rec).lower()
        if _is_user(rec) and text:
            last_user = text
            events.append(collapse(text, 200))
        if _is_assistant(rec) and text:
            last_assistant = text
            events.append(collapse(text, 200))
        tool = _is_tool(rec)
        if tool:
            tools.append(tool)
        if "error" in kind or rec.get("isError") or rec.get("is_error"):
            errors.append(collapse(text or kind, 240))
    return {
        "target": str(path),
        "kind": "grok-build",
        "event_count": count,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
    }
