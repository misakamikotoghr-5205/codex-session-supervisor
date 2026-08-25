#!/usr/bin/env python3
"""Hash workspace + transcript/snapshot evidence for stuck detection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.common import compute_fingerprint  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fingerprint main-task progress. Includes snapshot errors and transcript size so a thinking-only session does not look hard-stuck."
    )
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--file-index", help="FILE_INDEX.md to include mtimes")
    parser.add_argument("--progress", help="Optional progress.md to tail")
    parser.add_argument("--snapshot", help="Last snapshot markdown; hashes the Errors section")
    parser.add_argument("--transcript", help="Main-session transcript; hashes size+mtime")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    payload = compute_fingerprint(
        Path(args.workspace).resolve(),
        file_index=Path(args.file_index) if args.file_index else None,
        progress=Path(args.progress) if args.progress else None,
        snapshot=Path(args.snapshot) if args.snapshot else None,
        transcript=Path(args.transcript) if args.transcript else None,
    )
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(payload["fingerprint"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
