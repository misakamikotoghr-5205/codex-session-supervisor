"""Codex CLI rollout JSONL.

Layout cited from openai/codex rollout recorder:
`~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl`
Records use `type` + `payload` (`session_meta`, `event_msg`, `response_item`).
Sub-agent rollouts are children (`source` object / `parent_thread_id`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    apply_listing_flags,
    collapse,
    env_path,
    fake_home,
    file_bytes,
    files_from_tool_record,
    first_jsonl_records,
    home_dir,
    human_user_text,
    iso_mtime,
    iter_jsonl,
    tail_jsonl_records,
    trim_list,
    unique_keep_order,
)


def sessions_root() -> Path:
    # CODEX_HOME may be the home dir or the sessions dir itself.
    # Do not treat `(home / "rollout-dummy").parent.exists()` as a signal —
    # that is just `home.exists()`.
    override = env_path("CODEX_HOME") or env_path("CODEX_SESSIONS_DIR")
    if override:
        if override.name == "sessions" or any(override.glob("**/rollout-*.jsonl")):
            if (override / "sessions").is_dir() and not any(override.glob("rollout-*.jsonl")):
                return override / "sessions"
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
    for rec in first_jsonl_records(path, limit=40):
        typ = rec.get("type")
        payload = rec.get("payload") or {}
        if typ == "session_meta":
            record.id = payload.get("id") or record.id
            record.cwd = payload.get("cwd") or ""
            source = payload.get("source")
            if isinstance(source, dict):
                record.source = "subagent"
                record.extra["child"] = True
            else:
                record.source = source or ""
            record.parent_thread_id = payload.get("parent_thread_id") or ""
            if record.parent_thread_id:
                record.extra["child"] = True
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
    tail = tail_jsonl_records(path, limit=20)
    if tail:
        record.extra["tail_event_type"] = tail[-1].get("type") or ""
    return apply_listing_flags(record, path)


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
    files: list[str] = []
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
            files.extend(files_from_tool_record(rec))
        if text:
            events.append(collapse(str(text), 200))
    return {
        "target": str(path),
        "kind": "codex-rollout",
        "event_count": count,
        "bytes": file_bytes(path),
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
    }
