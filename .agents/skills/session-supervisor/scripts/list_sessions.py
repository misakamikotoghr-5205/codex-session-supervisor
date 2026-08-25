#!/usr/bin/env python3
"""List Codex rollout sessions read-only. Never writes session files."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def sessions_root() -> Path:
    home = os.environ.get("CODEX_HOME") or os.environ.get("CODEX_SESSIONS_DIR")
    if home:
        p = Path(home)
        if p.name == "sessions" or (p / "rollout-dummy").parent.exists():
            if (p / "sessions").is_dir():
                return p / "sessions"
            return p
        return p / "sessions"
    return Path.home() / ".codex" / "sessions"


def first_jsonl_records(path: Path, limit: int = 40) -> list[dict]:
    rows: list[dict] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i >= limit:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return rows


def extract_meta(path: Path) -> dict:
    records = first_jsonl_records(path)
    meta: dict = {
        "path": str(path),
        "mtime": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "bytes": path.stat().st_size,
        "id": path.stem,
        "cwd": "",
        "source": "",
        "first_user_intent": "",
        "parent_thread_id": "",
    }
    for rec in records:
        typ = rec.get("type")
        payload = rec.get("payload") or {}
        if typ == "session_meta":
            meta["id"] = payload.get("id") or meta["id"]
            meta["cwd"] = payload.get("cwd") or ""
            source = payload.get("source")
            if isinstance(source, dict):
                meta["source"] = "subagent"
            else:
                meta["source"] = source or ""
            meta["parent_thread_id"] = payload.get("parent_thread_id") or ""
        if not meta["first_user_intent"]:
            text = ""
            if typ == "event_msg" and payload.get("type") in (
                "user_message",
                "user_prompt",
            ):
                text = payload.get("message") or payload.get("text") or ""
            if typ == "response_item":
                inner = payload.get("payload") or payload
                if inner.get("role") == "user":
                    content = inner.get("content")
                    if isinstance(content, str):
                        text = content
                    elif isinstance(content, list):
                        text = " ".join(
                            str(part.get("text", ""))
                            for part in content
                            if isinstance(part, dict)
                        )
            if text and "environment_context" not in text:
                meta["first_user_intent"] = " ".join(text.split())[:240]
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description="List Codex sessions (read-only).")
    parser.add_argument("--cwd-contains", default="", help="Filter by session cwd")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = sessions_root()
    files = sorted(root.glob("**/rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    rows = []
    for path in files:
        row = extract_meta(path)
        if args.cwd_contains and args.cwd_contains not in (row.get("cwd") or ""):
            continue
        rows.append(row)
        if len(rows) >= args.limit:
            break

    if args.json:
        print(json.dumps({"root": str(root), "sessions": rows}, indent=2))
        return 0

    if not root.is_dir():
        print(f"no sessions directory: {root}")
        return 0
    if not rows:
        print(f"no rollout sessions under {root}")
        return 0
    for row in rows:
        print(
            f"{row['mtime']}  {row['id']}\n"
            f"  source={row['source'] or '-'} cwd={row['cwd'] or '-'}\n"
            f"  intent={row['first_user_intent'] or '-'}\n"
            f"  path={row['path']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
