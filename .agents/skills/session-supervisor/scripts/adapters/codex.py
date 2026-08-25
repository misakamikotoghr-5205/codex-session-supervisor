"""Codex CLI rollout JSONL.

Layout cited from openai/codex rollout recorder:
`~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl`
Records use `type` + `payload` (`session_meta`, `event_msg`, `response_item`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    collapse,
    env_path,
    fake_home,
    file_bytes,
    first_jsonl_records,
    home_dir,
    human_user_text,
    iso_mtime,
    iter_jsonl,
    redact,
    trim_list,
)


def sessions_root() -> Path:
    override = env_path("CODEX_HOME") or env_path("CODEX_SESSIONS_DIR")
    if override:
        if override.name == "sessions":
            return override
        return override / "sessions"
    return (fake_home() or home_dir()) / ".codex" / "sessions"


def _extract_meta(path: Path) -> SessionRecord:
    record = SessionRecord(
        kind="codex-rollout",
        id=path.stem,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
    )
    for rec in first_jsonl_records(path):
        typ = rec.get("type")
        payload = rec.get("payload") or {}
        if typ == "session_meta":
            record.id = payload.get("id") or record.id
            record.cwd = payload.get("cwd") or ""
            source = payload.get("source")
            if isinstance(source, dict):
                record.source = "subagent"
            else:
                record.source = source or ""
            record.parent_thread_id = payload.get("parent_thread_id") or ""
        if not record.first_user_intent:
            text = ""
            if typ == "event_msg" and payload.get("type") in (
                "user_message",
                "user_prompt",
            ):
                text = payload.get("message") or payload.get("text") or ""
            if typ == "response_item":
                inner = payload.get("payload") or payload
                if inner.get("role") == "user":
                    text = inner.get("content") or ""
                    if isinstance(text, list):
                        text = " ".join(
                            str(part.get("text", ""))
                            for part in text
                            if isinstance(part, dict)
                        )
            cleaned = human_user_text(str(text))
            if cleaned:
                record.first_user_intent = cleaned
    return record


def list_codex() -> list[SessionRecord]:
    root = sessions_root()
    if not root.is_dir():
        return []
    files = sorted(
        root.glob("**/rollout-*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return [_extract_meta(path) for path in files]


def summarize_codex(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        typ = rec.get("type")
        payload = rec.get("payload") or {}
        text = ""
        if typ == "event_msg":
            text = payload.get("message") or payload.get("text") or ""
            et = payload.get("type") or ""
            if et in ("user_message", "user_prompt") and text:
                last_user = str(text)
            if et in ("agent_message", "assistant_message") and text:
                last_assistant = str(text)
            if et in ("error", "tool_error") or "error" in str(et):
                errors.append(collapse(str(text), 240))
        if typ == "response_item":
            inner = payload.get("payload") or payload
            name = inner.get("name") or inner.get("type") or ""
            if name:
                tools.append(str(name))
        if text:
            events.append(collapse(str(text), 200))
    return {
        "target": str(path),
        "kind": "codex-rollout",
        "event_count": count,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "redacted_note": redact(""),
    }
