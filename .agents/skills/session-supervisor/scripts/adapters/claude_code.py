"""Claude Code local transcripts.

Official location (https://code.claude.com/docs/en/sessions.md):
`~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`
or `$CLAUDE_CONFIG_DIR/projects/...`.

Official docs say each line is a JSON object for a message/tool/metadata
entry, and that the exact entry format is internal. This adapter only
reads fields documented across Claude's own docs and widely observed
transcripts: `type`, `sessionId`, `cwd`, `message.content`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import (
    SessionRecord,
    apply_listing_flags,
    coerce_text,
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
    trim_list,
    unique_keep_order,
)


def claude_root() -> Path:
    override = env_path("CLAUDE_CONFIG_DIR")
    if override:
        return override / "projects"
    return (fake_home() or home_dir()) / ".claude" / "projects"


def _is_session_jsonl(path: Path) -> bool:
    if path.suffix != ".jsonl":
        return False
    # Skip auto-memory and other non-session files under the project dir.
    parts = {part.lower() for part in path.parts}
    if "memory" in parts:
        return False
    return True


def _user_text(rec: dict[str, Any]) -> str:
    if rec.get("type") not in {"user", None}:
        return ""
    message = rec.get("message")
    if rec.get("type") == "user" and isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "tool_result" for part in content
        ):
            return ""
    text = coerce_text(message if message is not None else rec.get("content"))
    return human_user_text(text)


def _assistant_text(rec: dict[str, Any]) -> str:
    if rec.get("type") not in {"assistant", None}:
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
    record = SessionRecord(
        kind="claude-project",
        id=path.stem,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
        source="claude-project",
    )
    for rec in first_jsonl_records(path, limit=80):
        if rec.get("sessionId") and record.id == path.stem:
            record.id = str(rec["sessionId"])
        if rec.get("cwd") and not record.cwd:
            record.cwd = str(rec["cwd"])
        if rec.get("gitBranch"):
            record.extra["git_branch"] = rec.get("gitBranch")
        if not record.first_user_intent:
            intent = _user_text(rec)
            if intent:
                record.first_user_intent = intent
    return apply_listing_flags(record, path)


def list_claude_code() -> list[SessionRecord]:
    root = claude_root()
    if not root.is_dir():
        return []
    files = [path for path in root.glob("**/*.jsonl") if path.is_file() and _is_session_jsonl(path)]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return [_extract_meta(path) for path in files]


def summarize_claude_code(path: Path, tail: int) -> dict[str, Any]:
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        user = _user_text(rec)
        if user:
            last_user = user
            events.append(collapse(user, 200))
        assistant = _assistant_text(rec)
        if assistant:
            last_assistant = assistant
            events.append(collapse(assistant, 200))
        tools.extend(_tools(rec))
        files.extend(files_from_tool_record(rec))
        if rec.get("type") in {"tool_result"} or (
            isinstance(rec.get("toolUseResult"), dict)
            and rec["toolUseResult"].get("is_error")
        ):
            err = coerce_text(rec.get("toolUseResult") or rec.get("content") or rec)
            if err:
                errors.append(collapse(err, 240))
        if rec.get("is_error") or rec.get("subtype") in {"error", "api_error"}:
            errors.append(collapse(coerce_text(rec), 240))
    return {
        "target": str(path),
        "kind": "claude-project",
        "event_count": count,
        "bytes": file_bytes(path),
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
    }
