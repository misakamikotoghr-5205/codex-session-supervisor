"""Objective first-pass understanding from the full history."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .common import collapse
from .store import connect, upsert_claim, upsert_md

CLAIM_KINDS = ("goal", "constraint", "tried", "worked", "failed", "node", "risk")


def _next_id(n: int) -> str:
    return f"C{n:03d}"


def extract_claims(history: dict[str, Any]) -> list[dict[str, str]]:
    """Tag every claim. No cheerleading — only what the history shows."""
    claims: list[dict[str, str]] = []
    events = history.get("events") or []
    users = [e for e in events if e.get("role") == "user" and e.get("text")]
    errors = [e for e in events if e.get("errors")]
    tools = []
    for e in events:
        tools.extend(e.get("tools") or [])
    files_hint = [e for e in events if e.get("role") in {"md", "progress"}]

    def add(kind: str, text: str, tag: str, evidence: str) -> None:
        claims.append(
            {
                "id": _next_id(len(claims) + 1),
                "kind": kind,
                "text": collapse(text, 400),
                "tag": tag,
                "evidence": evidence,
            }
        )

    if users:
        add("goal", users[0]["text"], "goal:first-user", f"event:{users[0]['index']}")
        if len(users) > 1:
            add(
                "tried",
                f"{len(users)} user turns across the full history (not a tail).",
                "tried:user-turns",
                f"events:{users[0]['index']}-{users[-1]['index']}",
            )
    else:
        add("risk", "No user intent found in the full history.", "risk:missing-goal", "history:empty-user")

    if tools:
        add(
            "tried",
            "Tools used: " + ", ".join(dict.fromkeys(tools)),
            "tried:tools",
            f"tool-count:{len(tools)}",
        )
    if errors:
        sample = errors[0]["errors"][0]
        add("failed", sample, "failed:error", f"event:{errors[0]['index']}")
        add(
            "risk",
            f"{len(errors)} error-bearing events in the full history.",
            "risk:errors",
            f"error-events:{len(errors)}",
        )
    else:
        add("worked", "No tool_result errors in the readable history.", "worked:no-tool-errors", "history:errors")

    if files_hint:
        add(
            "constraint",
            "Existing markdown/progress was read as history, not ignored.",
            "constraint:existing-md",
            files_hint[0].get("source") or "md",
        )

    last = next((e for e in reversed(events) if e.get("role") in {"assistant", "user"}), None)
    if last:
        add("node", collapse(last.get("text") or last["role"], 240), "node:current", f"event:{last['index']}")

    add(
        "constraint",
        f"Full history loaded: {history.get('event_count', 0)} events in {len(history.get('chunks') or [])} chunk(s).",
        "constraint:full-history",
        f"complete:{history.get('complete')}",
    )
    return claims


def render_understanding(run_id: str, history: dict[str, Any], claims: list[dict[str, str]]) -> str:
    lines = [
        "# Understanding",
        "",
        f"- run_id: {run_id}",
        f"- events_read: {history.get('event_count', 0)}",
        f"- chunks: {len(history.get('chunks') or [])}",
        f"- complete: {history.get('complete')}",
        f"- kind: {history.get('kind') or '-'}",
        f"- target: {history.get('target') or '-'}",
        "",
        "Objective reading of the full history. Every claim is tagged. No cheerleading.",
        "",
    ]
    for kind in CLAIM_KINDS:
        lines += [f"## {kind.capitalize()}", ""]
        rows = [c for c in claims if c["kind"] == kind]
        if not rows:
            lines += ["_none_", ""]
            continue
        lines += ["| id | tag | claim | evidence |", "|---|---|---|---|"]
        for c in rows:
            lines.append(f"| {c['id']} | {c['tag']} | {c['text']} | {c['evidence']} |")
        lines.append("")
    if history.get("notes"):
        lines += ["## Gaps", ""]
        lines.extend(f"- {n}" for n in history["notes"])
        lines.append("")
    return "\n".join(lines) + "\n"


def write_understanding(run_dir: Path, history: dict[str, Any], run_id: str = "") -> dict[str, Any]:
    dest = Path(run_dir)
    dest.mkdir(parents=True, exist_ok=True)
    claims = extract_claims(history)
    text = render_understanding(run_id or dest.name, history, claims)
    path = dest / "UNDERSTANDING.md"
    path.write_text(text, encoding="utf-8")
    conn = connect(dest)
    try:
        for claim in claims:
            upsert_claim(conn, claim["id"], claim["kind"], claim["text"], claim["tag"], claim["evidence"])
        upsert_md(
            conn,
            "UNDERSTANDING.md",
            "understanding",
            "index:first-reading",
            "Objective tagged reading of the full main-session history",
        )
        conn.commit()
    finally:
        conn.close()
    return {"path": str(path), "claims": claims, "events_read": history.get("event_count", 0)}
