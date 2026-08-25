"""Shared read-only helpers for session adapters."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


TARGET_KINDS = (
    "codex-rollout",
    "cursor-cloud",
    "cursor-local",
    "claude-code",
    "grok-build",
    "grok-agent",
    "workspace-only",
)

SECRET_RE = re.compile(
    r"(api[_-]?key|token|secret|password|authorization|bearer)\s*[:=]\s*\S+",
    re.I,
)
USER_QUERY_RE = re.compile(r"<user_query>\s*([\s\S]*?)\s*</user_query>", re.I)


@dataclass
class SessionRecord:
    kind: str
    id: str
    path: str
    mtime: str
    bytes: int
    cwd: str = ""
    source: str = ""
    first_user_intent: str = ""
    parent_thread_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fake_home() -> Path | None:
    raw = os.environ.get("SUPERVISOR_FAKE_HOME")
    return Path(raw) if raw else None


def home_dir() -> Path:
    return fake_home() or Path.home()


def env_path(name: str) -> Path | None:
    raw = os.environ.get(name)
    return Path(raw) if raw else None


def env_path_list(name: str) -> list[Path]:
    raw = os.environ.get(name, "")
    out: list[Path] = []
    for part in raw.split(os.pathsep):
        part = part.strip()
        if part:
            out.append(Path(part))
    return out


def iso_mtime(path: Path) -> str:
    return (
        datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def file_bytes(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def redact(text: str) -> str:
    return SECRET_RE.sub(r"\1: [redacted]", text)


def collapse(text: str, limit: int = 240) -> str:
    return redact(" ".join(str(text).split()))[:limit]


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict):
                    yield rec
    except OSError:
        return


def first_jsonl_records(path: Path, limit: int = 40) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rec in iter_jsonl(path):
        rows.append(rec)
        if len(rows) >= limit:
            break
    return rows


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [coerce_text(item) for item in value]
        return " ".join(part for part in parts if part)
    if isinstance(value, dict):
        if value.get("type") == "tool_use":
            return ""
        if value.get("type") == "tool_result":
            return ""
        for key in ("text", "thinking", "message", "content", "summary"):
            if key in value:
                text = coerce_text(value[key])
                if text:
                    return text
    return ""


def human_user_text(text: str) -> str:
    if not text:
        return ""
    match = USER_QUERY_RE.search(text)
    if match:
        text = match.group(1)
    lowered = text.lower()
    if "environment_context" in lowered or "<user_info>" in lowered:
        if not USER_QUERY_RE.search(text):
            return ""
    return collapse(text, 240)


def git_fingerprint(cwd: Path) -> dict[str, str]:
    def run(args: list[str]) -> str:
        try:
            out = subprocess.check_output(args, cwd=cwd, stderr=subprocess.DEVNULL)
            return out.decode("utf-8", "replace").strip()
        except (subprocess.CalledProcessError, FileNotFoundError, OSError):
            return ""

    return {
        "head": run(["git", "rev-parse", "HEAD"]),
        "status": run(["git", "status", "--porcelain"]),
        "diffstat": run(["git", "diff", "--stat"]),
        "last_commit": run(["git", "log", "-1", "--oneline"]),
    }


def record_for_file(kind: str, path: Path, session_id: str = "") -> SessionRecord:
    return SessionRecord(
        kind=kind,
        id=session_id or path.stem,
        path=str(path),
        mtime=iso_mtime(path),
        bytes=file_bytes(path),
    )


def detect_kind(path: Path) -> str:
    resolved = path.resolve() if path.exists() else path
    text = str(resolved)
    name = resolved.name
    if name.startswith("rollout-") and name.endswith(".jsonl"):
        return "codex-rollout"
    if "cloud-agent-transcripts" in text or name in {"transcript.json", "index.json", "events.json"}:
        return "cursor-cloud"
    if "agent-data/agent-transcripts" in text:
        return "grok-agent"
    if "agent-transcripts" in text:
        return "cursor-local"
    if "/.claude/projects/" in text or text.endswith(".claude/projects") or "/projects/" in text and ".claude" in text:
        return "claude-code"
    if name in {"summary.json", "updates.jsonl", "chat_history.jsonl"}:
        return "grok-build"
    if resolved.is_dir() and (
        (resolved / "summary.json").is_file()
        and (
            (resolved / "updates.jsonl").is_file()
            or (resolved / "chat_history.jsonl").is_file()
        )
    ):
        return "grok-build"
    if resolved.is_file() and resolved.suffix == ".jsonl":
        for rec in first_jsonl_records(resolved, limit=8):
            if rec.get("type") == "session_meta":
                return "codex-rollout"
            if rec.get("sessionId") and rec.get("type") in {"user", "assistant", "system"}:
                return "claude-code"
            if rec.get("role") in {"user", "assistant"} and isinstance(rec.get("message"), dict):
                if "agent-data" in text:
                    return "grok-agent"
                return "cursor-local"
            if rec.get("method") == "session/update" or rec.get("sessionUpdate"):
                return "grok-build"
    return "workspace-only"


def empty_summary(target: str) -> dict[str, Any]:
    return {
        "target": target,
        "kind": "workspace-only",
        "event_count": 0,
        "last_user": "",
        "last_assistant": "",
        "recent_events": [],
        "recent_tools": [],
        "errors": [],
    }


def trim_list(items: Iterable[str], tail: int) -> list[str]:
    values = [item for item in items if item]
    return values[-tail:]
