"""Cursor Cloud agent dumps.

Live listing/fetch is MCP (`list-cloud-agents`, `batch-fetch-details`).
This discovery adapter never calls those APIs and never sends a follow-up.
ACT send/resume lives in `adapters/act.py` (`POST /v1/agents/{id}/runs`).

It only reads dumps that `batch-fetch-details` already wrote, cited as:
`/tmp/cursor/cloud-agent-transcripts/<datetime-id>/<bcId>/`
with `index.json` plus optional `transcript.json` / `events.json`.

Override the dump root with `SUPERVISOR_CLOUD_TRANSCRIPT_ROOT`.
A still-running agent may appear in a dump; observe it, do not hijack it.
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
    file_bytes,
    files_from_tool_record,
    iso_mtime,
    load_json,
    trim_list,
    unique_keep_order,
)

RUNNING_STATUSES = {
    "RUNNING",
    "NOT_YET_STARTED",
    "WAITING_FOR_BACKGROUND_WORK",
}


def cloud_dump_root() -> Path:
    override = env_path("SUPERVISOR_CLOUD_TRANSCRIPT_ROOT")
    if override:
        return override
    return Path("/tmp/cursor/cloud-agent-transcripts")


def _agent_dirs(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    dirs: list[Path] = []
    for path in root.glob("*"):
        if not path.is_dir():
            continue
        # datetime-id / bcId  or a flat bcId dump
        children = [child for child in path.iterdir() if child.is_dir()]
        if children and any(
            (child / "transcript.json").is_file()
            or (child / "events.json").is_file()
            or (child / "index.json").is_file()
            for child in children
        ):
            dirs.extend(children)
        elif (
            (path / "transcript.json").is_file()
            or (path / "events.json").is_file()
            or (path / "index.json").is_file()
        ):
            dirs.append(path)
    return dirs


def _status_from(payload: Any) -> str:
    if isinstance(payload, dict):
        for key in ("status", "lifecycleStatus", "lifecycle_status"):
            value = payload.get(key)
            if value:
                return str(value)
    return ""


def _intent_from(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("name", "title", "summary", "prompt", "initialPrompt", "first_user_intent"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return collapse(value, 240)
    return ""


def _index_payload(agent_dir: Path) -> dict[str, Any]:
    for candidate in (
        agent_dir / "index.json",
        agent_dir.parent / "index.json",
    ):
        data = load_json(candidate)
        if isinstance(data, dict):
            agents = data.get("agents") or data.get("runs") or data.get("sessions")
            if isinstance(agents, list):
                for item in agents:
                    if isinstance(item, dict) and str(item.get("bcId") or item.get("id") or "") in {
                        agent_dir.name,
                        data.get("bcId"),
                    }:
                        return item
            if str(data.get("bcId") or data.get("id") or "") == agent_dir.name:
                return data
            if not agents:
                return data
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and str(item.get("bcId") or item.get("id") or "") == agent_dir.name:
                    return item
    return {}


def _transcript_messages(path: Path) -> list[dict[str, Any]]:
    data = load_json(path)
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("messages", "turns", "items", "conversation"):
            value = data.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def _extract_meta(agent_dir: Path) -> SessionRecord:
    transcript = agent_dir / "transcript.json"
    events = agent_dir / "events.json"
    marker = transcript if transcript.is_file() else events if events.is_file() else agent_dir
    index = _index_payload(agent_dir)
    status = _status_from(index)
    record = SessionRecord(
        kind="cursor-cloud",
        id=str(index.get("bcId") or index.get("id") or agent_dir.name),
        path=str(transcript if transcript.is_file() else agent_dir),
        mtime=iso_mtime(marker if marker.is_file() else agent_dir),
        bytes=file_bytes(transcript) if transcript.is_file() else 0,
        source="cursor-cloud",
        cwd=str(index.get("cwd") or index.get("repo") or ""),
        first_user_intent=_intent_from(index),
        extra={
            "status": status,
            "running": status in RUNNING_STATUSES,
            "url": index.get("url") or index.get("agentUrl") or "",
            "do_not_hijack": True,
        },
    )
    if transcript.is_file() and not record.first_user_intent:
        for rec in _transcript_messages(transcript):
            role = rec.get("role") or rec.get("type")
            if role in {"user", "human"}:
                text = coerce_text(rec.get("content") or rec.get("message") or rec.get("text"))
                if text:
                    record.first_user_intent = collapse(text, 240)
                    break
    return apply_listing_flags(record, marker if marker.exists() else agent_dir)


def list_cursor_cloud() -> list[SessionRecord]:
    root = cloud_dump_root()
    rows = [_extract_meta(path) for path in _agent_dirs(root)]
    rows.sort(key=lambda r: r.mtime, reverse=True)
    return rows


def summarize_cursor_cloud(path: Path, tail: int) -> dict[str, Any]:
    agent_dir = path if path.is_dir() else path.parent
    transcript = agent_dir / "transcript.json" if agent_dir.is_dir() else path
    if path.name == "transcript.json":
        transcript = path
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    last_user = ""
    last_assistant = ""
    count = 0
    if transcript.is_file():
        for rec in _transcript_messages(transcript):
            count += 1
            role = rec.get("role") or rec.get("type") or ""
            text = coerce_text(rec.get("content") or rec.get("message") or rec.get("text"))
            if role in {"user", "human"} and text:
                last_user = text
                events.append(collapse(text, 200))
            if role in {"assistant", "agent", "model"} and text:
                last_assistant = text
                events.append(collapse(text, 200))
            name = rec.get("name") or rec.get("tool") or rec.get("toolName")
            if name:
                tools.append(str(name))
            files.extend(files_from_tool_record(rec))
            if rec.get("error") or role in {"error"}:
                errors.append(collapse(str(rec.get("error") or text), 240))
    events_path = agent_dir / "events.json"
    event_payload = load_json(events_path)
    if isinstance(event_payload, list):
        for rec in event_payload:
            if isinstance(rec, dict) and str(rec.get("logLevel") or rec.get("level") or "").lower() in {
                "error",
                "err",
            }:
                errors.append(collapse(str(rec.get("title") or rec.get("detail") or rec), 240))
    index = _index_payload(agent_dir)
    status = _status_from(index)
    return {
        "target": str(path),
        "kind": "cursor-cloud",
        "event_count": count,
        "bytes": file_bytes(transcript) if transcript.is_file() else 0,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
        "status": status,
        "running": status in RUNNING_STATUSES,
        "do_not_hijack": True,
    }
