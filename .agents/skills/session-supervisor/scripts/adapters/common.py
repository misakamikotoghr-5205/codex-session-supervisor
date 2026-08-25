"""Shared read-only helpers for session adapters."""

from __future__ import annotations

import hashlib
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
    "grok-bot",
    "claude-project",
    "grok-build",
    "workspace-only",
)

KIND_ALIASES = {
    "auto": "auto",
    "codex": "codex-rollout",
    "codex-rollout": "codex-rollout",
    "cursor-cloud": "cursor-cloud",
    "cursor-local": "cursor-local",
    "grok-bot": "grok-bot",
    "grok-agent": "grok-bot",
    "grok-bot-cursor-transcript": "grok-bot",
    "claude": "claude-project",
    "claude-project": "claude-project",
    "claude-code": "claude-project",
    "grok-build": "grok-build",
    "workspace-only": "workspace-only",
    "workspace": "workspace-only",
}

CLI_KINDS = (
    "auto",
    "codex",
    "cursor-cloud",
    "cursor-local",
    "grok-bot",
    "claude",
    "grok-build",
    "workspace-only",
)

SECRET_ASSIGN_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*\S.+"
)
BEARER_RE = re.compile(r"(?i)\bbearer\s+\S+")
KEY_BLOB_RE = re.compile(r"(?i)\bsk-[A-Za-z0-9_-]{3,}\b")
USER_QUERY_RE = re.compile(r"<user_query>\s*([\s\S]*?)\s*</user_query>", re.I)
HIDDEN_PROMPT_RE = re.compile(r"\[SAND_HIDDEN_PROMPT\]")
SUBAGENT_RE = re.compile(r"^sand-subagent-")
CWD_RE = re.compile(
    r"(?im)(?:workspace\s*path|cwd|current working directory|working[_ ]directory)\s*[:=]\s*([^\s<]+)"
)
SKIP_WALK_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox"}
ALLOW_DOT_DIRS = {".agent", ".supervisor"}
PROGRESS_CANDIDATES = (
    "progress.md",
    "PROGRESS.md",
    ".agent/progress.md",
    "NOTES.md",
)

DEFAULT_GROWING_WINDOW = 180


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


def resolve_kind(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key not in KIND_ALIASES:
        raise SystemExit(f"unknown kind: {raw}")
    return KIND_ALIASES[key]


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


def growing_window(window_s: int | None = None) -> int:
    if window_s is not None:
        return window_s
    raw = os.environ.get("SUPERVISOR_GROWING_WINDOW")
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    return DEFAULT_GROWING_WINDOW


def redact(text: str) -> str:
    if not text:
        return text
    # Swallow `Authorization: Bearer <token>` as one secret before the
    # assignment regex can leave the token sitting after `[redacted]`.
    text = BEARER_RE.sub("[redacted]", text)
    text = SECRET_ASSIGN_RE.sub(
        lambda m: m.group(0).split(":")[0].split("=")[0] + ": [redacted]", text
    )
    text = KEY_BLOB_RE.sub("[redacted]", text)
    return text


def collapse(text: str, limit: int = 240) -> str:
    return redact(" ".join(str(text).split()))[:limit]


def is_hidden_prompt(text: str) -> bool:
    return bool(HIDDEN_PROMPT_RE.search(text or ""))


def is_excluded_session_id(session_id: str, exclude_ids: Iterable[str] | None = None) -> bool:
    if not session_id:
        return False
    if SUBAGENT_RE.match(session_id):
        return True
    exclude = set(exclude_ids or [])
    env_self = os.environ.get("SUPERVISOR_SELF_ID", "")
    if env_self:
        exclude.add(env_self)
    return session_id in exclude or any(session_id.startswith(item) for item in exclude if item)


def is_growing(path: Path, window_s: int | None = None) -> bool:
    window = growing_window(window_s)
    try:
        age = datetime.now(timezone.utc).timestamp() - path.stat().st_mtime
    except OSError:
        return False
    return 0 <= age <= window


def apply_listing_flags(record: SessionRecord, path: Path, window_s: int | None = None) -> SessionRecord:
    record.extra.setdefault("growing", is_growing(path, window_s))
    if record.parent_thread_id or record.source == "subagent":
        record.extra.setdefault("child", True)
    if SUBAGENT_RE.match(record.id) or SUBAGENT_RE.match(path.name) or SUBAGENT_RE.match(path.parent.name):
        record.extra["child"] = True
        record.extra["skip_as_main"] = True
    return record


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


def tail_jsonl_records(path: Path, limit: int = 40, max_bytes: int = 256_000) -> list[dict[str, Any]]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    chunk = data[-max_bytes:] if len(data) > max_bytes else data
    text = chunk.decode("utf-8", "replace")
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(rec, dict):
            rows.append(rec)
    return rows[-limit:]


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
    if not text or is_hidden_prompt(text):
        return ""
    match = USER_QUERY_RE.search(text)
    if match:
        text = match.group(1)
    if is_hidden_prompt(text):
        return ""
    lowered = text.lower()
    if "environment_context" in lowered or "<user_info>" in lowered:
        if not USER_QUERY_RE.search(text):
            return ""
    return collapse(text, 240)


def role_message_user_text(rec: dict[str, Any]) -> str:
    if rec.get("role") not in {"user", "human"}:
        return ""
    message = rec.get("message")
    text = coerce_text(message if message is not None else rec.get("content"))
    return human_user_text(text)


def role_message_assistant_text(rec: dict[str, Any]) -> str:
    if rec.get("role") not in {"assistant", "model"}:
        return ""
    message = rec.get("message")
    text = coerce_text(message if message is not None else rec.get("content"))
    if is_hidden_prompt(text):
        return ""
    return text


def message_content_blocks(rec: dict[str, Any]) -> list[Any]:
    message = rec.get("message")
    content = message.get("content") if isinstance(message, dict) else rec.get("content")
    return content if isinstance(content, list) else []


def raw_record_text(rec: dict[str, Any]) -> str:
    message = rec.get("message")
    return coerce_text(message if message is not None else rec.get("content"))


def extract_cwd_from_text(text: str) -> str:
    if not text:
        return ""
    match = CWD_RE.search(text)
    if not match:
        return ""
    value = match.group(1).strip().strip("\"'")
    if value.startswith("<"):
        return ""
    return value


def extract_cwd_from_record(rec: dict[str, Any]) -> str:
    cwd = rec.get("cwd") or rec.get("workspace") or rec.get("workspace_path")
    if isinstance(cwd, str) and cwd.strip() and not cwd.startswith("<"):
        return cwd.strip()
    return extract_cwd_from_text(raw_record_text(rec))


def role_message_tools(rec: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for part in message_content_blocks(rec):
        if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name"):
            names.append(str(part["name"]))
    return names


def tool_result_errors(rec: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for part in message_content_blocks(rec):
        if not isinstance(part, dict) or part.get("type") != "tool_result":
            continue
        if not (part.get("is_error") or part.get("isError")):
            continue
        content = part.get("content")
        if isinstance(content, str):
            text = content
        else:
            text = coerce_text(content)
        if text:
            errors.append(collapse(text, 240))
    return errors


def is_readable(path: Path) -> bool:
    try:
        if path.is_file():
            with path.open("rb") as fh:
                fh.read(1)
            return True
        if path.is_dir():
            next(path.iterdir(), None)
            return True
    except OSError:
        return False
    return False


def is_git_repo(cwd: Path | None) -> bool:
    if cwd is None or not cwd.exists():
        return False
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            stderr=subprocess.DEVNULL,
        )
        return out.decode("utf-8", "replace").strip() == "true"
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return False


def recent_workspace_files(root: Path | None, limit: int = 40) -> list[Path]:
    if root is None or not root.is_dir():
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if name in ALLOW_DOT_DIRS or not (name.startswith(".") or name in SKIP_WALK_DIRS)
        ]
        for name in filenames:
            path = Path(dirpath) / name
            if path.is_file():
                found.append(path)
        if len(found) > 400:
            break
    found.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return found[:limit]


def workspace_progress_text(root: Path | None, tail: int = 20) -> str:
    if root is None:
        return ""
    for rel in PROGRESS_CANDIDATES:
        path = root / rel
        if path.is_file() and is_readable(path):
            return tail_text(path, tail)
    return ""


def summarize_role_message_jsonl(path: Path, kind: str, tail: int) -> dict[str, Any]:
    if path.is_file() and not is_readable(path):
        summary = empty_summary(str(path))
        summary["kind"] = kind
        summary["unreadable"] = True
        summary["note"] = (
            f"Transcript exists but is unreadable: {path}. "
            "Host Read() tools may refuse /home/box/agent-data as a protected store. "
            "If this Python adapter also cannot read it, use workspace-only."
        )
        return summary
    events: list[str] = []
    errors: list[str] = []
    tools: list[str] = []
    files: list[str] = []
    last_user = ""
    last_assistant = ""
    cwd = ""
    count = 0
    for rec in iter_jsonl(path):
        count += 1
        if not cwd:
            cwd = extract_cwd_from_record(rec)
        if rec.get("type") == "turn_ended" and (rec.get("status") == "error" or rec.get("error")):
            errors.append(collapse(f"{rec.get('status', '')} {rec.get('error', '')}".strip(), 240))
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
        errors.extend(tool_result_errors(rec))
        if rec.get("error") or rec.get("is_error"):
            errors.append(collapse(str(rec.get("error") or rec.get("content") or rec), 240))
    return {
        "target": str(path),
        "kind": kind,
        "event_count": count,
        "bytes": file_bytes(path),
        "cwd": cwd,
        "last_user": collapse(last_user, 400),
        "last_assistant": collapse(last_assistant, 400),
        "recent_events": trim_list(events, tail),
        "recent_tools": trim_list(tools, tail),
        "errors": errors[-10:],
        "files_touched": unique_keep_order(files)[-40:],
    }


def files_from_tool_record(rec: dict[str, Any]) -> list[str]:
    found: list[str] = []
    message = rec.get("message")
    content = message.get("content") if isinstance(message, dict) else rec.get("content")
    blocks = content if isinstance(content, list) else []
    payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
    inner = payload.get("payload") if isinstance(payload.get("payload"), dict) else payload
    candidates = list(blocks)
    if isinstance(inner, dict):
        candidates.append(inner)
        if isinstance(inner.get("input"), dict):
            candidates.append(inner["input"])
    if isinstance(rec.get("input"), dict):
        candidates.append(rec["input"])
    for block in candidates:
        if not isinstance(block, dict):
            continue
        inp = block.get("input") if isinstance(block.get("input"), dict) else block
        for key in ("file_path", "path", "target_file", "file"):
            value = inp.get(key) if isinstance(inp, dict) else None
            if isinstance(value, str) and value and not value.startswith("<"):
                found.append(value)
    return found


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
        "is_git": run(["git", "rev-parse", "--is-inside-work-tree"]) == "true",
    }


def git_status_files(cwd: Path) -> list[str]:
    status = git_fingerprint(cwd).get("status") or ""
    files: list[str] = []
    for line in status.splitlines():
        path = line[3:].strip() if len(line) > 3 else ""
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path:
            files.append(path)
    return files


def snapshot_error_text(path: Path) -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    parts = re.split(r"\n## Errors\n", text, maxsplit=1)
    if len(parts) < 2:
        return ""
    body = re.split(r"\n## ", parts[1], maxsplit=1)[0]
    return body.strip()


def file_index_paths(index: Path) -> list[Path]:
    if not index.is_file():
        return []
    paths: list[Path] = []
    for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("|") or line.startswith("| path") or line.startswith("|---"):
            continue
        cols = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if not cols or cols[0] in {"path", ""}:
            continue
        paths.append(Path(cols[0]))
    return paths


def stat_token(path: Path) -> str:
    try:
        st = path.stat()
        return f"{path}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return f"{path}:missing"


def tail_text(path: Path, n: int = 20) -> str:
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-n:])


def compute_fingerprint(
    workspace: Path,
    file_index: Path | None = None,
    progress: Path | None = None,
    snapshot: Path | None = None,
    transcript: Path | None = None,
    errors: Iterable[str] | None = None,
) -> dict[str, Any]:
    git = git_fingerprint(workspace)
    parts = [git["head"], git["status"], git["diffstat"]]
    if not git.get("is_git"):
        for path in recent_workspace_files(workspace, limit=30):
            parts.append(stat_token(path))
    if file_index:
        for raw in file_index_paths(file_index):
            path = raw if raw.is_absolute() else workspace / raw
            parts.append(stat_token(path))
    if progress:
        parts.append(tail_text(progress))
    if snapshot:
        parts.append(snapshot_error_text(snapshot))
    if errors:
        parts.append("\n".join(errors))
    if transcript:
        parts.append(stat_token(transcript))
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
    return {
        "fingerprint": digest,
        "workspace": str(workspace),
        "head": git["head"],
        "dirty": bool(git["status"].strip()),
        "is_git": bool(git.get("is_git")),
        "transcript_grew_signal": stat_token(transcript) if transcript else "",
    }


def workspace_match_score(row: SessionRecord, workspace: str) -> int:
    if not workspace:
        return 0
    needles: list[str] = []
    raw = workspace.rstrip("/")
    if raw:
        needles.append(raw)
    try:
        resolved = str(Path(raw).resolve())
        if resolved not in needles:
            needles.append(resolved)
    except OSError:
        pass
    name = Path(raw).name
    if name and name not in needles:
        needles.append(name)
    blob = " ".join(
        [
            row.cwd or "",
            row.path,
            row.first_user_intent or "",
            row.id,
            str(row.extra.get("workspace") or ""),
        ]
    )
    score = 0
    for index, needle in enumerate(needles):
        if needle and needle in blob:
            score = max(score, 3 - index)
    return score


def detect_kind(path: Path) -> str:
    resolved = path.resolve() if path.exists() else path
    text = str(resolved)
    name = resolved.name
    if name.startswith("rollout-") and name.endswith(".jsonl"):
        return "codex-rollout"
    if "cloud-agent-transcripts" in text or name in {"transcript.json", "index.json"}:
        return "cursor-cloud"
    if "agent-data/agent-transcripts" in text:
        return "grok-bot"
    if "agent-transcripts" in text:
        return "cursor-local"
    if "/.claude/projects/" in text or ".claude/projects" in text:
        return "claude-project"
    if name in {"summary.json", "updates.jsonl", "chat_history.jsonl", "events.jsonl"}:
        return "grok-build"
    if resolved.is_dir() and (resolved / "summary.json").is_file() and (
        (resolved / "chat_history.jsonl").is_file()
        or (resolved / "events.jsonl").is_file()
        or (resolved / "updates.jsonl").is_file()
    ):
        return "grok-build"
    if resolved.is_file() and resolved.suffix == ".jsonl":
        for rec in first_jsonl_records(resolved, limit=8):
            if rec.get("type") == "session_meta":
                return "codex-rollout"
            if rec.get("sessionId") and rec.get("type") in {"user", "assistant", "system"}:
                return "claude-project"
            if rec.get("role") in {"user", "assistant"} and isinstance(rec.get("message"), dict):
                return "grok-bot" if "agent-data" in text else "cursor-local"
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
        "files_touched": [],
        "bytes": 0,
    }


def trim_list(items: Iterable[str], tail: int) -> list[str]:
    values = [item for item in items if item]
    return values[-tail:]


def unique_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def agent_data_roots() -> list[Path]:
    roots: list[Path] = []
    roots.extend(env_path_list("SUPERVISOR_GROK_AGENT_ROOTS"))
    home = fake_home() or home_dir()
    for candidate in (
        Path("/home/box/agent-data/agent-transcripts"),
        home / "agent-data" / "agent-transcripts",
    ):
        if candidate not in roots:
            roots.append(candidate)
    return roots
