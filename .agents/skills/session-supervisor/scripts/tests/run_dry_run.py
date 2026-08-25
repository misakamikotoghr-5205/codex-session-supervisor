#!/usr/bin/env python3
"""Local dry-run: list and snapshot non-Codex fixtures."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from test_adapters import SCRIPT_DIR, activate_fixture, build_fixture  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="supervisor-dry-run-") as raw:
        root = Path(raw)
        paths = build_fixture(root)
        env = activate_fixture(paths)
        listed = subprocess.check_output(
            [sys.executable, str(SCRIPT_DIR / "list_sessions.py"), "--json", "--kind", "auto"],
            env=env,
            text=True,
        )
        payload = json.loads(listed)
        print("listed kinds:", sorted({row["kind"] for row in payload["sessions"]}))
        print("workspace_fallback:", payload["workspace_fallback"])
        for row in payload["sessions"]:
            print(f"  {row['kind']:14} {row['id']:16} {row['first_user_intent']}")
        for label, path in (
            ("codex-rollout", paths["codex"]),
            ("claude-project", paths["claude"]),
            ("cursor-local", paths["cursor"]),
            ("grok-build", paths["grok_dir"]),
            ("grok-bot", paths["grok_bot"]),
            ("cursor-cloud", paths["cloud_idle"]),
        ):
            text = subprocess.check_output(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "snapshot_session.py"),
                    "--path",
                    str(path),
                    "--workspace",
                    str(root),
                ],
                env=env,
                text=True,
            )
            kind_line = next(line for line in text.splitlines() if line.startswith("- kind:"))
            print(f"snapshot {label}: {kind_line}")
        expected = {
            "codex-rollout",
            "claude-project",
            "cursor-local",
            "cursor-cloud",
            "grok-build",
            "grok-bot",
        }
        found = {row["kind"] for row in payload["sessions"]}
        missing = expected - found
        if missing or payload["workspace_fallback"]:
            print("missing kinds:", sorted(missing), file=sys.stderr)
            return 1
        print("dry-run ok: adapters listed and snapshotted more than Codex rollouts")
        print("act tests: python3 scripts/tests/test_act.py")
        print("auto tests: python3 scripts/tests/test_auto.py")
        print("spine tests: python3 scripts/tests/test_spine.py")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
