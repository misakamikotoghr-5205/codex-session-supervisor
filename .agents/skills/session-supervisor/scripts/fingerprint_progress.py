#!/usr/bin/env python3
"""Hash workspace + optional file-index evidence for stuck detection."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def run_git(cwd: Path, args: list[str]) -> str:
    try:
        out = subprocess.check_output(["git", *args], cwd=cwd, stderr=subprocess.DEVNULL)
        return out.decode("utf-8", "replace")
    except (subprocess.CalledProcessError, FileNotFoundError, OSError):
        return ""


def file_index_paths(index: Path) -> list[Path]:
    if not index.is_file():
        return []
    paths: list[Path] = []
    for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("|") or line.startswith("| path") or line.startswith("|---"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Fingerprint main-task progress.")
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--file-index", help="FILE_INDEX.md to include mtimes")
    parser.add_argument("--progress", help="Optional progress.md to tail")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    parts = [
        run_git(workspace, ["rev-parse", "HEAD"]),
        run_git(workspace, ["status", "--porcelain"]),
        run_git(workspace, ["diff", "--stat"]),
    ]
    if args.file_index:
        index = Path(args.file_index)
        root = workspace
        for raw in file_index_paths(index):
            path = raw if raw.is_absolute() else root / raw
            parts.append(stat_token(path))
    if args.progress:
        parts.append(tail_text(Path(args.progress)))

    blob = "\n".join(parts).encode("utf-8")
    digest = hashlib.sha256(blob).hexdigest()
    payload = {
        "fingerprint": digest,
        "workspace": str(workspace),
        "head": run_git(workspace, ["rev-parse", "HEAD"]).strip(),
        "dirty": bool(run_git(workspace, ["status", "--porcelain"]).strip()),
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
