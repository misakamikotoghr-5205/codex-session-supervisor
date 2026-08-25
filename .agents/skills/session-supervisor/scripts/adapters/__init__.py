"""Thin session-discovery adapters. Formats are cited in references/session-adapters.md."""

from __future__ import annotations

from pathlib import Path

from .claude_code import list_claude_code, summarize_claude_code
from .codex import list_codex, summarize_codex
from .common import (
    CLI_KINDS,
    KIND_ALIASES,
    TARGET_KINDS,
    SessionRecord,
    compute_fingerprint,
    detect_kind,
    git_fingerprint,
    git_status_files,
    is_excluded_session_id,
    is_readable,
    resolve_kind,
    unique_keep_order,
    workspace_match_score,
)
from .cursor_cloud import list_cursor_cloud, summarize_cursor_cloud
from .cursor_local import find_cursor_local, list_cursor_local, summarize_cursor_local
from .grok_bot import find_grok_bot, list_grok_bot, summarize_grok_bot
from .grok_build import list_grok_build, summarize_grok_build
from .workspace import summarize_workspace

LISTERS = {
    "codex-rollout": list_codex,
    "claude-project": list_claude_code,
    "cursor-local": lambda: list_cursor_local(include_agent_data=True),
    "cursor-cloud": list_cursor_cloud,
    "grok-build": list_grok_build,
    "grok-bot": list_grok_bot,
}

SUMMARIZERS = {
    "codex-rollout": summarize_codex,
    "claude-project": summarize_claude_code,
    "cursor-local": summarize_cursor_local,
    "cursor-cloud": summarize_cursor_cloud,
    "grok-build": summarize_grok_build,
    "grok-bot": summarize_grok_bot,
    "workspace-only": summarize_workspace,
}


def list_sessions(
    kinds: list[str] | None = None,
    cwd_contains: str = "",
    limit: int = 20,
    exclude_ids: list[str] | None = None,
    mains_only: bool = False,
    growing_only: bool = False,
    workspace: str = "",
) -> list[SessionRecord]:
    resolved: list[str] = []
    if not kinds or kinds == ["auto"]:
        resolved = [k for k in TARGET_KINDS if k != "workspace-only"]
    else:
        for kind in kinds:
            name = resolve_kind(kind)
            if name == "auto":
                resolved = [k for k in TARGET_KINDS if k != "workspace-only"]
                break
            if name != "workspace-only":
                resolved.append(name)
    wanted = set(resolved)
    rows: list[SessionRecord] = []
    seen_paths: set[str] = set()
    auto_mode = not kinds or kinds == ["auto"] or "auto" in (kinds or [])
    for kind in ("codex-rollout", "claude-project", "cursor-cloud", "cursor-local", "grok-bot", "grok-build"):
        if kind not in wanted:
            continue
        if kind == "cursor-local":
            found = list_cursor_local(include_agent_data=not auto_mode)
        else:
            found = LISTERS[kind]()
        for row in found:
            key = str(Path(row.path).resolve()) if Path(row.path).exists() else row.path
            if key in seen_paths:
                continue
            seen_paths.add(key)
            rows.append(row)
    exclude = list(exclude_ids or [])
    filtered: list[SessionRecord] = []
    for row in rows:
        if is_excluded_session_id(row.id, exclude) or row.path in exclude:
            continue
        if row.extra.get("skip_as_main"):
            continue
        if mains_only and row.extra.get("child"):
            continue
        if growing_only and not row.extra.get("growing"):
            continue
        blob = " ".join(
            [
                row.cwd or "",
                row.path,
                row.first_user_intent or "",
                row.id,
            ]
        )
        if cwd_contains and cwd_contains not in blob:
            continue
        filtered.append(row)
    filtered.sort(
        key=lambda r: (
            workspace_match_score(r, workspace),
            1 if r.extra.get("growing") else 0,
            r.mtime,
        ),
        reverse=True,
    )
    if limit > 0:
        filtered = filtered[:limit]
    return filtered


def find_session(session_id: str, kinds: list[str] | None = None) -> SessionRecord | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    direct = Path(sid)
    if direct.exists():
        kind = detect_kind(direct)
        return SessionRecord(
            kind=kind,
            id=direct.parent.name if direct.parent.name == direct.stem else direct.stem,
            path=str(direct),
            mtime="",
            bytes=0,
        )
    for row in list_sessions(kinds=kinds, limit=0, exclude_ids=[]):
        if row.id == sid or row.path == sid or Path(row.path).name == sid:
            return row
        if sid in row.path:
            return row
    wanted = set()
    if kinds and kinds != ["auto"]:
        wanted = {resolve_kind(kind) for kind in kinds if resolve_kind(kind) != "auto"}
    if not wanted or "grok-bot" in wanted:
        found = find_grok_bot(sid)
        if found:
            return found
    if not wanted or "cursor-local" in wanted:
        found = find_cursor_local(sid)
        if found:
            return found
    return None


def snapshot_summary(
    path: Path | None,
    kind: str,
    tail: int,
    workspace: Path | None = None,
) -> dict:
    kind = resolve_kind(kind) if kind not in SUMMARIZERS and kind != "auto" else kind
    if kind == "auto" and path is not None:
        kind = detect_kind(path)
    if path is not None and path.exists() and not is_readable(path) and kind != "workspace-only":
        summary = summarize_workspace(tail, workspace=workspace)
        summary["target"] = str(path)
        summary["note"] = (
            f"Transcript exists but is unreadable: {path}. "
            "Host Read() tools may refuse /home/box/agent-data as a protected store. "
            "Stay workspace-only and supervise from working-tree files."
        )
        summary["unreadable"] = True
        return summary
    if kind == "workspace-only" or path is None:
        return summarize_workspace(tail, workspace=workspace)
    summarizer = SUMMARIZERS.get(kind)
    if summarizer is None:
        raise SystemExit(f"unknown kind: {kind}")
    return summarizer(path, tail)


__all__ = [
    "CLI_KINDS",
    "KIND_ALIASES",
    "LISTERS",
    "SUMMARIZERS",
    "TARGET_KINDS",
    "SessionRecord",
    "compute_fingerprint",
    "detect_kind",
    "find_session",
    "git_fingerprint",
    "git_status_files",
    "list_sessions",
    "resolve_kind",
    "snapshot_summary",
    "unique_keep_order",
]
