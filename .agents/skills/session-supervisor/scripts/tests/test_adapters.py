#!/usr/bin/env python3
"""Prove listing/snapshot works for more than Codex rollouts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[5]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import detect_kind, list_sessions, snapshot_summary  # noqa: E402


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def build_fixture(root: Path) -> dict[str, Path]:
    home = root / "home"
    cloud = root / "cloud"
    grok_agent = root / "agent-data" / "agent-transcripts"

    codex = jsonl(
        home / ".codex" / "sessions" / "2026" / "08" / "25" / "rollout-2026-08-25T00-00-00-codex1.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {"id": "codex-1", "cwd": "/tmp/demo", "source": "cli"},
            },
            {
                "type": "event_msg",
                "payload": {"type": "user_message", "message": "Fix the flaky Codex test"},
            },
            {
                "type": "event_msg",
                "payload": {"type": "agent_message", "message": "Inspecting the test file"},
            },
            {"type": "response_item", "payload": {"name": "shell"}},
            {"type": "event_msg", "payload": {"type": "error", "message": "timeout"}},
        ],
    )

    claude = jsonl(
        home / ".claude" / "projects" / "-tmp-demo" / "claude-1.jsonl",
        [
            {
                "type": "user",
                "sessionId": "claude-1",
                "cwd": "/tmp/demo",
                "timestamp": "2026-08-25T00:00:00.000Z",
                "message": {"role": "user", "content": "Fix the flaky Claude test"},
            },
            {
                "type": "assistant",
                "sessionId": "claude-1",
                "cwd": "/tmp/demo",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "Reading the failing test"},
                        {"type": "tool_use", "name": "Read", "input": {"file_path": "t.py"}},
                    ],
                },
            },
        ],
    )

    cursor = jsonl(
        home
        / ".cursor"
        / "projects"
        / "tmp-demo"
        / "agent-transcripts"
        / "cursor-1"
        / "cursor-1.jsonl",
        [
            {
                "role": "user",
                "message": {
                    "content": [
                        {
                            "type": "text",
                            "text": "<user_query>\nFix the flaky Cursor test\n</user_query>",
                        }
                    ]
                },
            },
            {
                "role": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "Inspecting"},
                        {"type": "tool_use", "name": "Read", "input": {"path": "t.py"}},
                    ]
                },
            },
            {"type": "turn_ended", "status": "error", "error": "User aborted request"},
        ],
    )

    grok_dir = home / ".grok" / "sessions" / "%2Ftmp%2Fdemo" / "grok-1"
    write(
        grok_dir / "summary.json",
        json.dumps(
            {
                "info": {"id": "grok-1", "cwd": "/tmp/demo"},
                "created_at": "2026-08-25T00:00:00Z",
                "generated_title": "Fix flaky Grok Build test",
            }
        ),
    )
    grok_updates = jsonl(
        grok_dir / "updates.jsonl",
        [
            {
                "timestamp": 1750000000000,
                "method": "session/update",
                "params": {
                    "sessionId": "grok-1",
                    "update": {
                        "sessionUpdate": "user_message_chunk",
                        "content": {"type": "text", "text": "Fix the flaky Grok Build test"},
                    },
                },
            },
            {
                "timestamp": 1750000001000,
                "method": "session/update",
                "params": {
                    "sessionId": "grok-1",
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": "I will inspect the test"},
                    },
                },
            },
            {
                "timestamp": 1750000002000,
                "method": "session/update",
                "params": {
                    "sessionId": "grok-1",
                    "update": {"sessionUpdate": "tool_call", "title": "Read", "kind": "read"},
                },
            },
        ],
    )

    grok_bot = jsonl(
        grok_agent / "agent-99" / "turn-1.jsonl",
        [
            {
                "role": "user",
                "message": {
                    "content": [
                        {
                            "type": "text",
                            "text": "<user_query>\nFix the flaky Grok Bot test\n</user_query>",
                        }
                    ]
                },
            },
            {
                "role": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "On it"},
                        {"type": "tool_use", "name": "Grep", "input": {"pattern": "flaky"}},
                    ]
                },
            },
        ],
    )

    write(
        cloud / "20260825T000000Z" / "index.json",
        json.dumps(
            {
                "agents": [
                    {
                        "bcId": "bc-idle",
                        "status": "IDLE",
                        "name": "Fix flaky Cloud test",
                        "url": "https://cursor.com/agents/bc-idle",
                    },
                    {
                        "bcId": "bc-running",
                        "status": "RUNNING",
                        "name": "Still running main task",
                        "url": "https://cursor.com/agents/bc-running",
                    },
                ]
            }
        ),
    )
    write(
        cloud / "20260825T000000Z" / "bc-idle" / "transcript.json",
        json.dumps(
            [
                {"role": "user", "content": "Fix the flaky Cloud test"},
                {"role": "assistant", "content": "Checking CI"},
            ]
        ),
    )
    write(
        cloud / "20260825T000000Z" / "bc-running" / "transcript.json",
        json.dumps(
            [
                {"role": "user", "content": "Keep implementing"},
                {"role": "assistant", "content": "Still working"},
            ]
        ),
    )

    return {
        "home": home,
        "cloud": cloud,
        "grok_agent": grok_agent,
        "codex": codex,
        "claude": claude,
        "cursor": cursor,
        "grok_updates": grok_updates,
        "grok_dir": grok_dir,
        "grok_bot": grok_bot,
        "cloud_idle": cloud / "20260825T000000Z" / "bc-idle" / "transcript.json",
    }


def activate_fixture(paths: dict[str, Path]) -> dict[str, str]:
    env = os.environ.copy()
    env["SUPERVISOR_FAKE_HOME"] = str(paths["home"])
    env["SUPERVISOR_CLOUD_TRANSCRIPT_ROOT"] = str(paths["cloud"])
    env["SUPERVISOR_GROK_AGENT_ROOTS"] = str(paths["grok_agent"])
    return env


class AdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths = build_fixture(self.root)
        self.env = activate_fixture(self.paths)
        os.environ.update(
            {
                "SUPERVISOR_FAKE_HOME": self.env["SUPERVISOR_FAKE_HOME"],
                "SUPERVISOR_CLOUD_TRANSCRIPT_ROOT": self.env["SUPERVISOR_CLOUD_TRANSCRIPT_ROOT"],
                "SUPERVISOR_GROK_AGENT_ROOTS": self.env["SUPERVISOR_GROK_AGENT_ROOTS"],
            }
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_list_covers_non_codex_kinds(self) -> None:
        rows = list_sessions(limit=20)
        kinds = {row.kind for row in rows}
        self.assertIn("codex-rollout", kinds)
        self.assertIn("claude-code", kinds)
        self.assertIn("cursor-local", kinds)
        self.assertIn("cursor-cloud", kinds)
        self.assertIn("grok-build", kinds)
        self.assertIn("grok-agent", kinds)
        by_kind = {row.kind: row for row in rows}
        self.assertIn("flaky Codex", by_kind["codex-rollout"].first_user_intent)
        self.assertIn("flaky Claude", by_kind["claude-code"].first_user_intent)
        self.assertIn("flaky Cursor", by_kind["cursor-local"].first_user_intent)
        self.assertIn("flaky Grok Build", by_kind["grok-build"].first_user_intent)
        self.assertIn("flaky Grok Bot", by_kind["grok-agent"].first_user_intent)
        running = [row for row in rows if row.kind == "cursor-cloud" and row.extra.get("running")]
        self.assertTrue(running)
        self.assertTrue(all(row.extra.get("do_not_hijack") for row in running))

    def test_snapshot_each_kind(self) -> None:
        cases = [
            (self.paths["codex"], "codex-rollout", "Codex"),
            (self.paths["claude"], "claude-code", "Claude"),
            (self.paths["cursor"], "cursor-local", "Cursor"),
            (self.paths["grok_dir"], "grok-build", "Grok Build"),
            (self.paths["grok_bot"], "grok-agent", "Grok Bot"),
            (self.paths["cloud_idle"], "cursor-cloud", "Cloud"),
        ]
        for path, kind, needle in cases:
            self.assertEqual(detect_kind(path), kind)
            summary = snapshot_summary(path, kind, tail=8)
            self.assertEqual(summary["kind"], kind)
            self.assertIn(needle, summary["last_user"])
            self.assertGreaterEqual(summary["event_count"], 1)

    def test_cli_json_and_snapshot_markdown(self) -> None:
        listed = subprocess.check_output(
            [sys.executable, str(SCRIPT_DIR / "list_sessions.py"), "--json", "--limit", "20"],
            env=self.env,
            text=True,
        )
        payload = json.loads(listed)
        kinds = {row["kind"] for row in payload["sessions"]}
        self.assertGreaterEqual(len(kinds), 5)
        self.assertFalse(payload["workspace_fallback"])
        out = self.root / "snap.md"
        subprocess.check_call(
            [
                sys.executable,
                str(SCRIPT_DIR / "snapshot_session.py"),
                "--path",
                str(self.paths["claude"]),
                "--out",
                str(out),
                "--workspace",
                str(REPO_ROOT) if (REPO_ROOT / ".git").exists() else str(self.root),
            ],
            env=self.env,
        )
        text = out.read_text(encoding="utf-8")
        self.assertIn("kind: claude-code", text)
        self.assertIn("Fix the flaky Claude test", text)

    def test_validate_overview_accepts_new_kind(self) -> None:
        overview = write(
            self.root / "OVERVIEW.md",
            """# Supervisor overview

- main_session_kind: claude-code

## Goal
- user_goal: watch another session

## Status
- phase: snapshot

## Stuck verdict
- status: healthy

## Nodes
| id | kind | status | slug | node md | original files | purpose of this node |
|---|---|---|---|---|---|---|
| N001 | goal | open | restated-goal | [n.md](n.md) | — | restates what done means |

## Papers
| title | url | purpose | serves_node | one-line use |
|---|---|---|---|---|
| Example paper | https://arxiv.org/abs/0000.00000 | diagnose: stall class | N001 | why this stalls |

## Skills
| name | url | purpose | serves_node | one-line use |
|---|---|---|---|---|
| Example skill | https://github.com/example/skill | tooling: snapshot | N001 | read-only snapshot |

## Blockers and remedies
| blocker | first_seen | overview_remedy | source_row | tried | outcome |
|---|---|---|---|---|---|
| none | — | — | — | no |  |

## Search volume
- initial_queries: 24
- papers_kept: 6
- skills_kept: 6
""",
        )
        target = write(
            self.root / "TARGET.md",
            """# Target

- kind: claude-code
- id: claude-1
- path_or_url: /tmp/demo
""",
        )
        subprocess.check_call(
            [
                sys.executable,
                str(SCRIPT_DIR / "validate_overview.py"),
                str(overview),
                "--target",
                str(target),
                "--strict-search-counts",
            ]
        )


if __name__ == "__main__":
    unittest.main()
