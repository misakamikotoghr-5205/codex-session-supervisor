#!/usr/bin/env python3
"""Read-only snapshot of a Codex rollout or a workspace fallback."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


SECRET_RE = re.compile(
    r"(api[_-]?key|token|secret|password|authorization|bearer)\s*[:=]\s*\S+",
    re.I,
)


def redact(text: str) -> str:
    return SECRET_RE.sub(r"\1: [redacted]", text)


def git_fingerprint(cwd: Path) -> dict:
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


def iter_jsonl(path: Path):
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def summarize_rollout(path: Path, tail: int) -> dict:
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
                last_user = text
            if et in ("agent_message", "assistant_message") and text:
                last_assistant = text
            if et in ("error", "tool_error") or "error" in et:
                errors.append(redact(" ".join(str(text).split())[:240]))
        if typ == "response_item":
            inner = payload.get("payload") or payload
            name = inner.get("name") or inner.get("type") or ""
            if name:
                tools.append(str(name))
        if text:
            events.append(redact(" ".join(str(text).split())[:200]))
    return {
        "event_count": count,
        "last_user": redact(" ".join(last_user.split())[:400]),
        "last_assistant": redact(" ".join(last_assistant.split())[:400]),
        "recent_events": events[-tail:],
        "recent_tools": tools[-tail:],
        "errors": errors[-10:],
    }


def render(md: dict) -> str:
    lines = [
        f"# Snapshot {md['utc']}",
        "",
        f"- target: {md['target']}",
        f"- workspace: {md['workspace']}",
        f"- git_head: {md['git']['head'] or '-'}",
        f"- last_commit: {md['git']['last_commit'] or '-'}",
        "",
        "## Last user intent",
        "",
        md.get("last_user") or "_none_",
        "",
        "## Last assistant text",
        "",
        md.get("last_assistant") or "_none_",
        "",
        "## Recent tools",
        "",
    ]
    tools = md.get("recent_tools") or []
    lines.append(", ".join(tools) if tools else "_none_")
    lines += ["", "## Errors", ""]
    errors = md.get("errors") or []
    if errors:
        lines.extend(f"- {e}" for e in errors)
    else:
        lines.append("_none_")
    lines += ["", "## Git status", "", "```", md["git"]["status"] or "(clean or not a git repo)", "```", ""]
    lines += ["## Diff stat", "", "```", md["git"]["diffstat"] or "(none)", "```", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only snapshot of a session.")
    parser.add_argument("--rollout", help="Path to Codex rollout JSONL")
    parser.add_argument("--workspace", default=".", help="Git workspace to fingerprint")
    parser.add_argument("--out", help="Write markdown to this path")
    parser.add_argument("--tail", type=int, default=12)
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary = {
        "utc": utc,
        "target": args.rollout or "workspace-only",
        "workspace": str(workspace),
        "git": git_fingerprint(workspace),
        "last_user": "",
        "last_assistant": "",
        "recent_tools": [],
        "errors": [],
    }
    if args.rollout:
        path = Path(args.rollout)
        if not path.is_file():
            raise SystemExit(f"rollout not found: {path}")
        summary.update(summarize_rollout(path, args.tail))

    text = render(summary)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(str(out))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
