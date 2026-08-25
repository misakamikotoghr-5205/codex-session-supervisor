"""Thin session-discovery adapters. Formats are cited in references/session-adapters.md."""

from __future__ import annotations

from pathlib import Path

from .claude_code import list_claude_code, summarize_claude_code
from .codex import list_codex, summarize_codex
from .common import (
    TARGET_KINDS,
    SessionRecord,
    detect_kind,
    git_fingerprint,
    iso_mtime,
)
from .cursor_cloud import list_cursor_cloud, summarize_cursor_cloud
from .cursor_local import list_cursor_local, summarize_cursor_local
from .grok_agent import list_grok_agent, summarize_grok_agent
from .grok_build import list_grok_build, summarize_grok_build
from .workspace import summarize_workspace

LISTERS = {
    "codex-rollout": list_codex,
    "claude-code": list_claude_code,
    "cursor-local": list_cursor_local,
    "cursor-cloud": list_cursor_cloud,
    "grok-build": list_grok_build,
    "grok-agent": list_grok_agent,
}

SUMMARIZERS = {
    "codex-rollout": summarize_codex,
    "claude-code": summarize_claude_code,
    "cursor-local": summarize_cursor_local,
    "cursor-cloud": summarize_cursor_cloud,
    "grok-build": summarize_grok_build,
    "grok-agent": summarize_grok_agent,
    "workspace-only": summarize_workspace,
}


def list_sessions(
    kinds: list[str] | None = None,
    cwd_contains: str = "",
    limit: int = 20,
    exclude_ids: list[str] | None = None,
) -> list[SessionRecord]:
    wanted = set(kinds or TARGET_KINDS) - {"workspace-only"}
    rows: list[SessionRecord] = []
    for kind in LISTERS:
        if kind not in wanted:
            continue
        rows.extend(LISTERS[kind]())
    exclude = set(exclude_ids or [])
    filtered: list[SessionRecord] = []
    for row in rows:
        if row.id in exclude or row.path in exclude:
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
    filtered.sort(key=lambda r: r.mtime, reverse=True)
    if limit > 0:
        filtered = filtered[:limit]
    return filtered


def snapshot_summary(path: Path | None, kind: str, tail: int) -> dict:
    if kind == "workspace-only" or path is None:
        return summarize_workspace(tail)
    summarizer = SUMMARIZERS.get(kind)
    if summarizer is None:
        raise SystemExit(f"unknown kind: {kind}")
    return summarizer(path, tail)


__all__ = [
    "LISTERS",
    "SUMMARIZERS",
    "TARGET_KINDS",
    "SessionRecord",
    "detect_kind",
    "git_fingerprint",
    "iso_mtime",
    "list_sessions",
    "snapshot_summary",
]
