#!/usr/bin/env python3
"""Prove listing/snapshot works for more than Codex rollouts, and the listed bugs stay fixed."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
SKILL_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[5]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import detect_kind, find_session, list_sessions, snapshot_summary  # noqa: E402
from adapters.common import compute_fingerprint, redact, resolve_kind  # noqa: E402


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
    agent_data = root / "agent-data" / "agent-transcripts"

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
            {"type": "response_item", "payload": {"name": "shell", "input": {"command": "ls"}}},
            {"type": "event_msg", "payload": {"type": "error", "message": "timeout"}},
        ],
    )
    jsonl(
        home / ".codex" / "sessions" / "2026" / "08" / "25" / "rollout-2026-08-25T00-00-01-child.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {
                    "id": "codex-child",
                    "cwd": "/tmp/demo",
                    "source": {"subagent": {}},
                    "parent_thread_id": "codex-1",
                },
            }
        ],
    )

    claude = jsonl(
        home / ".claude" / "projects" / "-tmp-demo" / "claude-1.jsonl",
        [
            {
                "type": "user",
                "sessionId": "claude-1",
                "cwd": "/tmp/demo",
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
                        {"type": "text", "text": "<user_query>\nFix the flaky Cursor test\n</user_query>"}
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
    grok_history = jsonl(
        grok_dir / "chat_history.jsonl",
        [
            {"role": "user", "content": "Fix the flaky Grok Build test"},
            {"role": "assistant", "content": "I will inspect the test"},
        ],
    )
    jsonl(
        grok_dir / "events.jsonl",
        [{"type": "error", "text": "tool failed"}],
    )

    grok_bot = jsonl(
        agent_data / "bot-99" / "bot-99.jsonl",
        [
            {
                "role": "user",
                "message": {
                    "content": [
                        {
                            "type": "text",
                            "text": "<user_info>\nWorkspace Path: /tmp/demo\n</user_info>",
                        }
                    ]
                },
            },
            {
                "role": "user",
                "message": {
                    "content": [{"type": "text", "text": "[SAND_HIDDEN_PROMPT] ignore this"}]
                },
            },
            {
                "role": "user",
                "message": {
                    "content": [
                        {"type": "text", "text": "<user_query>\nFix the flaky Grok Bot test\n</user_query>"}
                    ]
                },
            },
            {
                "role": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "On it"},
                        {
                            "type": "tool_use",
                            "name": "Read",
                            "input": {"path": "/tmp/demo/t.py"},
                        },
                    ]
                },
            },
            {
                "role": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "is_error": True,
                            "content": "Read refused: protected store",
                        }
                    ]
                },
            },
        ],
    )
    jsonl(
        agent_data / "sand-subagent-1" / "sand-subagent-1.jsonl",
        [
            {
                "role": "user",
                "message": {"content": [{"type": "text", "text": "<user_query>subagent\n</user_query>"}]},
            }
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
        "agent_data": agent_data,
        "codex": codex,
        "claude": claude,
        "cursor": cursor,
        "grok_history": grok_history,
        "grok_dir": grok_dir,
        "grok_bot": grok_bot,
        "cloud_idle": cloud / "20260825T000000Z" / "bc-idle" / "transcript.json",
    }


def activate_fixture(paths: dict[str, Path]) -> dict[str, str]:
    env = os.environ.copy()
    env["SUPERVISOR_FAKE_HOME"] = str(paths["home"])
    env["SUPERVISOR_CLOUD_TRANSCRIPT_ROOT"] = str(paths["cloud"])
    env["SUPERVISOR_GROK_AGENT_ROOTS"] = str(paths["agent_data"])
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
        rows = list_sessions(kinds=["auto"], limit=20)
        kinds = {row.kind for row in rows}
        self.assertEqual(
            kinds,
            {
                "codex-rollout",
                "claude-project",
                "cursor-local",
                "cursor-cloud",
                "grok-build",
                "grok-bot",
            },
        )
        by_kind = {row.kind: row for row in rows}
        self.assertIn("flaky Codex", by_kind["codex-rollout"].first_user_intent)
        self.assertIn("flaky Claude", by_kind["claude-project"].first_user_intent)
        self.assertIn("flaky Cursor", by_kind["cursor-local"].first_user_intent)
        self.assertIn("flaky Grok Build", by_kind["grok-build"].first_user_intent)
        self.assertIn("flaky Grok Bot", by_kind["grok-bot"].first_user_intent)
        self.assertEqual(by_kind["grok-bot"].cwd, "/tmp/demo")
        self.assertNotIn("ignore this", by_kind["grok-bot"].first_user_intent)
        ids = {row.id for row in rows}
        self.assertNotIn("sand-subagent-1", ids)
        children = [row for row in rows if row.id == "codex-child"]
        self.assertTrue(children)
        self.assertTrue(children[0].extra.get("child"))
        agent_data_kinds = {row.kind for row in rows if "agent-data" in row.path}
        self.assertEqual(agent_data_kinds, {"grok-bot"})

    def test_exclude_id_and_kind_alias(self) -> None:
        rows = list_sessions(kinds=["claude"], exclude_ids=["claude-1"])
        self.assertEqual(rows, [])
        rows = list_sessions(kinds=["codex"], exclude_ids=["codex-1"], mains_only=True)
        self.assertEqual(rows, [])

    def test_snapshot_each_kind(self) -> None:
        cases = [
            (self.paths["codex"], "codex-rollout", "Codex"),
            (self.paths["claude"], "claude-project", "Claude"),
            (self.paths["cursor"], "cursor-local", "Cursor"),
            (self.paths["grok_dir"], "grok-build", "Grok Build"),
            (self.paths["grok_bot"], "grok-bot", "Grok Bot"),
            (self.paths["cloud_idle"], "cursor-cloud", "Cloud"),
        ]
        for path, kind, needle in cases:
            self.assertEqual(detect_kind(path), kind)
            summary = snapshot_summary(path, kind, tail=8)
            self.assertEqual(summary["kind"], kind)
            self.assertIn(needle, summary["last_user"])
            self.assertGreaterEqual(summary["event_count"], 1)

    def test_cli_snapshot_includes_step3_fields(self) -> None:
        listed = subprocess.check_output(
            [sys.executable, str(SCRIPT_DIR / "list_sessions.py"), "--json", "--kind", "auto"],
            env=self.env,
            text=True,
        )
        payload = json.loads(listed)
        self.assertFalse(payload["workspace_fallback"])
        out = self.root / "snapshots" / "2026-08-25T00-00-00Z.md"
        subprocess.check_call(
            [
                sys.executable,
                str(SCRIPT_DIR / "snapshot_session.py"),
                "--kind",
                "claude",
                "--id",
                "claude-1",
                "--workspace",
                str(REPO_ROOT) if (REPO_ROOT / ".git").exists() else str(self.root),
                "--out",
                str(out),
            ],
            env=self.env,
        )
        text = out.read_text(encoding="utf-8")
        self.assertIn("kind: claude-project", text)
        self.assertIn("fingerprint:", text)
        self.assertIn("## Files touched", text)
        self.assertIn("grew:", text)
        self.assertIn("Fix the flaky Claude test", text)

    def test_validate_fresh_template_and_vendored_skill(self) -> None:
        template = SKILL_DIR / "templates" / "OVERVIEW.md"
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "validate_overview.py"), str(template)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        overview = write(
            self.root / "OVERVIEW.md",
            """# Supervisor overview

- main_session_kind: claude-project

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
| Local skill | .supervisor/run/vendor-skills/foo | tooling: snapshot | N001 | vendored |

## Blockers and remedies
| blocker | first_seen | overview_remedy | source_row | tried | outcome |
|---|---|---|---|---|---|

## Search volume
- initial_queries: 24
- papers_kept: 6
- skills_kept: 6
""",
        )
        target = write(
            self.root / "TARGET.md",
            """# Target

- kind: claude-project
- id: claude-1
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

    def test_redact_bearer_and_init_root(self) -> None:
        redacted = redact("Authorization: Bearer sk-abc")
        self.assertNotIn("sk-abc", redacted)
        self.assertIn("[redacted]", redacted)
        self.assertEqual(redacted, "Authorization: [redacted]")
        proc = subprocess.run(
            [str(SCRIPT_DIR / "init_run.sh"), "--root"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("usage:", proc.stderr)

    def test_growing_window_honors_env(self) -> None:
        os.environ["SUPERVISOR_GROWING_WINDOW"] = "600"
        rows = list_sessions(kinds=["claude"], limit=5)
        self.assertTrue(rows)
        self.assertTrue(rows[0].extra.get("growing"))
        os.environ["SUPERVISOR_GROWING_WINDOW"] = "0"
        rows = list_sessions(kinds=["claude"], limit=5)
        self.assertTrue(rows)
        self.assertFalse(rows[0].extra.get("growing"))
        os.environ.pop("SUPERVISOR_GROWING_WINDOW", None)

    def test_fingerprint_includes_snapshot_errors_and_transcript(self) -> None:
        snap = write(
            self.root / "snap.md",
            "# Snapshot\n\n## Errors\n\n- timeout\n\n## Git status\n",
        )
        first = compute_fingerprint(self.root, snapshot=snap, transcript=self.paths["codex"])
        write(snap, "# Snapshot\n\n## Errors\n\n- timeout\n- new boom\n\n## Git status\n")
        second = compute_fingerprint(self.root, snapshot=snap, transcript=self.paths["codex"])
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        git_only = compute_fingerprint(self.root)
        with_transcript = compute_fingerprint(self.root, transcript=self.paths["codex"])
        self.assertNotEqual(git_only["fingerprint"], with_transcript["fingerprint"])

    def test_workspace_ranks_grok_bot_over_unrelated_codex(self) -> None:
        drill_id = "347861df-b33f-481d-97c5-7d26d0a02d9f"
        worker = self.root / "supervisor-drill-worker"
        write(worker / "progress.md", "drill worker still implementing\n")
        jsonl(
            self.paths["home"]
            / ".codex"
            / "sessions"
            / "2026"
            / "08"
            / "25"
            / "rollout-2026-08-25T02-18-00-screambrake.jsonl",
            [
                {
                    "type": "session_meta",
                    "payload": {"id": "screambrake", "cwd": "/tmp/ScreamBrake", "source": "cli"},
                },
                {
                    "type": "event_msg",
                    "payload": {"type": "user_message", "message": "Unrelated ScreamBrake work"},
                },
            ],
        )
        jsonl(
            self.paths["agent_data"] / drill_id / f"{drill_id}.jsonl",
            [
                {
                    "role": "user",
                    "message": {
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    "<user_info>\nWorkspace Path: "
                                    f"{worker}\n</user_info>"
                                ),
                            }
                        ]
                    },
                },
                {
                    "role": "user",
                    "message": {
                        "content": [
                            {
                                "type": "text",
                                "text": "<user_query>\nImplement the drill worker\n</user_query>",
                            }
                        ]
                    },
                },
                {
                    "role": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": "Writing files"},
                            {
                                "type": "tool_use",
                                "name": "Write",
                                "input": {"path": str(worker / "app.py")},
                            },
                        ]
                    },
                },
            ],
        )
        ranked = list_sessions(
            kinds=["auto"],
            workspace=str(worker),
            limit=1,
        )
        self.assertEqual(ranked[0].kind, "grok-bot")
        self.assertEqual(ranked[0].id, drill_id)
        self.assertEqual(ranked[0].cwd, str(worker))
        found = find_session(drill_id, kinds=["grok-bot"])
        self.assertIsNotNone(found)
        self.assertEqual(found.id, drill_id)
        summary = snapshot_summary(Path(found.path), "grok-bot", tail=8, workspace=worker)
        self.assertIn("Implement the drill worker", summary["last_user"])
        self.assertIn("Write", summary["recent_tools"])
        self.assertIn(str(worker / "app.py"), summary["files_touched"])

    def test_snapshot_grok_bot_tool_result_and_alias(self) -> None:
        self.assertEqual(resolve_kind("grok-bot-cursor-transcript"), "grok-bot")
        summary = snapshot_summary(self.paths["grok_bot"], "grok-bot-cursor-transcript", tail=8)
        self.assertEqual(summary["kind"], "grok-bot")
        self.assertIn("Fix the flaky Grok Bot test", summary["last_user"])
        self.assertIn("Read", summary["recent_tools"])
        self.assertIn("/tmp/demo/t.py", summary["files_touched"])
        self.assertTrue(any("protected store" in err for err in summary["errors"]))
        target = write(
            self.root / "TARGET.md",
            "# Target\n\n- kind: grok-bot-cursor-transcript\n- id: bot-99\n",
        )
        overview = write(
            self.root / "alias-overview.md",
            """# Supervisor overview

- main_session_kind: grok-bot-cursor-transcript

## Goal
- user_goal: watch grok bot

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

## Skills
| name | url | purpose | serves_node | one-line use |
|---|---|---|---|---|

## Blockers and remedies
| blocker | first_seen | overview_remedy | source_row | tried | outcome |
|---|---|---|---|---|---|

## Search volume
- initial_queries: 0
- papers_kept: 0
- skills_kept: 0
""",
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_DIR / "validate_overview.py"),
                str(overview),
                "--target",
                str(target),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_unreadable_transcript_and_nongit_workspace(self) -> None:
        worker = self.root / "nongit-worker"
        write(worker / "progress.md", "still writing the worker files\n")
        write(worker / "app.py", "print('hi')\n")
        locked = write(worker / "locked.jsonl", '{"role":"user"}\n')
        locked.chmod(0)
        try:
            summary = snapshot_summary(locked, "grok-bot", tail=8, workspace=worker)
            text = subprocess.check_output(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "snapshot_session.py"),
                    "--kind",
                    "workspace-only",
                    "--workspace",
                    str(worker),
                ],
                env=self.env,
                text=True,
            )
        finally:
            locked.chmod(0o644)
        self.assertEqual(summary["kind"], "workspace-only")
        self.assertTrue(summary.get("unreadable") or "unreadable" in (summary.get("note") or "").lower())
        self.assertIn("not a git repo", text)
        self.assertIn("still writing the worker files", text)
        first = compute_fingerprint(worker)
        write(worker / "app.py", "print('changed')\n")
        second = compute_fingerprint(worker)
        self.assertFalse(first["is_git"])
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])


if __name__ == "__main__":
    unittest.main()
