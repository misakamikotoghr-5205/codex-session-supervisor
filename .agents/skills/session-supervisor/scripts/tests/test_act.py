#!/usr/bin/env python3
"""Prove live nudge + resume gating: send when paused, queue when running."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.act import (  # noqa: E402
    ActRequest,
    act,
    append_act_log,
    extract_nudge,
    payload_summary,
    safe_argv,
)
from adapters.common import redact  # noqa: E402


DIRECTIVES = """# Directives for the main session

## Blocker

Looping on the same Read error. Authorization: Bearer sk-abc123

## What the supervisor already tried

Overview row recovery: retry with a smaller file.

## What you should do next

1. Read DIRECTIVES.md
2. Fix t.py then rerun the test

## What you should not redo

Do not rewrite the feature from scratch.
"""


class ActTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        os.environ.pop("CURSOR_API_KEY", None)
        os.environ.pop("SUPERVISOR_SEND_HOOK", None)

    def tearDown(self) -> None:
        self.tmp.cleanup()
        os.environ.pop("CURSOR_API_KEY", None)
        os.environ.pop("SUPERVISOR_SEND_HOOK", None)

    def test_extract_nudge_is_not_the_whole_overview(self) -> None:
        nudge = extract_nudge(DIRECTIVES, path=".supervisor/run/DIRECTIVES.md")
        self.assertIn("What you should do next", nudge)
        self.assertIn("What you should not redo", nudge)
        self.assertNotIn("What the supervisor already tried", nudge)
        self.assertIn("DIRECTIVES.md", nudge)

    def test_send_when_paused_cursor_cloud(self) -> None:
        os.environ["CURSOR_API_KEY"] = "test-key"
        calls: list[tuple] = []

        def http(method, url, headers, body, timeout):
            calls.append((method, url, headers, body))
            return 201, '{"id":"run-1"}'

        result = act(
            ActRequest(
                kind="cursor-cloud",
                id="bc-idle",
                status="PAUSED",
                message="Continue the worker task",
            ),
            http=http,
        )
        self.assertEqual(result.action, "sent")
        self.assertEqual(result.backend, "cursor-cloud-api")
        self.assertEqual(len(calls), 1)
        self.assertIn("/v1/agents/bc-idle/runs", calls[0][1])
        self.assertIn("Continue the worker task", calls[0][3].decode("utf-8"))

    def test_queue_when_running_does_not_send(self) -> None:
        os.environ["CURSOR_API_KEY"] = "test-key"
        calls: list = []

        def http(*_args, **_kwargs):
            calls.append(1)
            return 201, "{}"

        result = act(
            ActRequest(
                kind="cursor-cloud",
                id="bc-running",
                status="RUNNING",
                message="Do not hijack",
                verdict="stuck",
            ),
            http=http,
        )
        self.assertEqual(result.action, "queued")
        self.assertEqual(calls, [])
        self.assertIn("409", result.reason)

    def test_cloud_409_is_queued_not_retried(self) -> None:
        os.environ["CURSOR_API_KEY"] = "test-key"
        hits = {"n": 0}

        def http(*_args, **_kwargs):
            hits["n"] += 1
            return 409, '{"error":"agent_busy"}'

        result = act(
            ActRequest(
                kind="cursor-cloud",
                id="bc-1",
                status="IDLE",
                message="try follow-up",
            ),
            http=http,
        )
        self.assertEqual(result.action, "queued")
        self.assertEqual(result.http_status, 409)
        self.assertEqual(hits["n"], 1)

    def test_resume_paused_cli_backends(self) -> None:
        seen: list[list[str]] = []

        def runner(argv, env, timeout):
            seen.append(argv)
            return 0, "ok", ""

        cases = [
            ("codex", "codex-rollout", "codex-exec-resume", "sid-1"),
            ("claude", "claude-project", "claude-print-resume", "claude-1"),
            ("grok-build", "grok-build", "grok-print-resume", "grok-1"),
        ]
        for raw, kind, backend, sid in cases:
            seen.clear()
            result = act(
                ActRequest(kind=raw, id=sid, status="paused", message="next step"),
                runner=runner,
            )
            self.assertEqual(result.action, "sent", result.reason)
            self.assertEqual(result.kind, kind)
            self.assertEqual(result.backend, backend)
            self.assertTrue(seen)
            self.assertIn(sid, seen[0])
            self.assertIn("next step", seen[0])

    def test_skip_when_no_backend(self) -> None:
        result = act(
            ActRequest(
                kind="workspace-only",
                id="",
                status="idle",
                message="Continue",
            )
        )
        self.assertEqual(result.action, "unavailable")
        self.assertIn("DIRECTIVES.md", result.reason)

    def test_grok_bot_needs_send_to_agent(self) -> None:
        result = act(
            ActRequest(
                kind="grok-bot",
                id="347861df-b33f-481d-97c5-7d26d0a02d9f",
                status="idle",
                message="Resume the drill worker",
            )
        )
        self.assertEqual(result.action, "needs_host_tool")
        self.assertEqual(result.host_tool, "SendToAgent")
        self.assertEqual(result.id, "347861df-b33f-481d-97c5-7d26d0a02d9f")

    def test_grok_bot_hook_sends_when_idle(self) -> None:
        os.environ["SUPERVISOR_SEND_HOOK"] = "/bin/true"
        seen: list[tuple] = []

        def runner(argv, env, timeout):
            seen.append((argv, env))
            return 0, "ok", ""

        result = act(
            ActRequest(
                kind="grok-bot",
                id="347861df-b33f-481d-97c5-7d26d0a02d9f",
                status="paused",
                message="Resume the drill worker",
            ),
            runner=runner,
        )
        self.assertEqual(result.action, "sent")
        self.assertEqual(result.backend, "send-hook")
        self.assertEqual(seen[0][1]["SUPERVISOR_ACT_MESSAGE"], "Resume the drill worker")

    def test_redact_secrets_in_act_log(self) -> None:
        log = self.root / "act-log.jsonl"
        request = ActRequest(
            kind="workspace-only",
            id="none",
            status="idle",
            message="Authorization: Bearer sk-abc123 continue",
        )
        result = act(request)
        append_act_log(log, request, result)
        text = log.read_text(encoding="utf-8")
        self.assertNotIn("sk-abc123", text)
        self.assertIn("[redacted]", text)
        self.assertNotIn("sk-abc123", payload_summary(request.message))
        self.assertNotIn("sk-abc123", redact(result.reason) if "sk-abc" in result.reason else "ok")

    def test_cli_paused_send_and_running_skip(self) -> None:
        directives = self.root / "DIRECTIVES.md"
        directives.write_text(DIRECTIVES, encoding="utf-8")
        env = os.environ.copy()
        env["CURSOR_API_KEY"] = "test-key"
        paused = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "act_session.py"),
                "--kind",
                "cursor-cloud",
                "--id",
                "bc-idle",
                "--status",
                "paused",
                "--directives",
                str(directives),
                "--dry-run",
                "--json",
            ],
            env=env,
            text=True,
        )
        payload = json.loads(paused)
        self.assertEqual(payload["action"], "sent")
        self.assertIn("Fix t.py", payload["message"])
        running = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "act_session.py"),
                "--kind",
                "grok-bot",
                "--id",
                "347861df-b33f-481d-97c5-7d26d0a02d9f",
                "--status",
                "RUNNING",
                "--directives",
                str(directives),
                "--json",
            ],
            env=env,
            text=True,
        )
        queued = json.loads(running)
        self.assertEqual(queued["action"], "queued")
        log = (self.root / "act-log.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("sk-abc123", log)
        self.assertIn("queued", log)
        self.assertIn("sent", log)

    def test_missing_cloud_key_is_unavailable(self) -> None:
        result = act(
            ActRequest(kind="cursor-cloud", id="bc-1", status="idle", message="go")
        )
        self.assertEqual(result.action, "unavailable")
        self.assertIn("CURSOR_API_KEY", result.reason)

    def test_resume_finished_unfinished_skips_healthy_complete(self) -> None:
        seen: list[list[str]] = []

        def runner(argv, env, timeout):
            seen.append(argv)
            return 0, "ok", ""

        result = act(
            ActRequest(
                kind="codex",
                id="sid-done",
                status="finished",
                verdict="complete",
                message="Continue the leftover work",
            ),
            runner=runner,
        )
        self.assertEqual(result.action, "sent")
        self.assertTrue(seen)
        healthy = act(
            ActRequest(
                kind="codex",
                id="sid-done",
                status="finished",
                verdict="healthy",
                message="Do not nudge a successful finish",
            ),
            runner=runner,
        )
        self.assertEqual(healthy.action, "skipped")

    def test_log_omits_nudge_body_and_secrets(self) -> None:
        log = self.root / "act-log.jsonl"
        request = ActRequest(
            kind="codex",
            id="sid-secret",
            status="paused",
            message="Authorization: Bearer sk-abc123 continue the worker",
        )

        def runner(argv, env, timeout):
            self.assertTrue(any("sk-abc123" in item for item in argv))
            return 0, "ok", ""

        result = act(request, runner=runner)
        self.assertEqual(result.action, "sent")
        self.assertNotIn("sk-abc123", " ".join(result.argv))
        append_act_log(log, request, result)
        text = log.read_text(encoding="utf-8")
        self.assertNotIn("sk-abc123", text)
        self.assertIn("[nudge]", text)
        self.assertIn("who", text)
        self.assertEqual(safe_argv(["codex", "exec", "resume", "sid", request.message], request.message)[-1], "[nudge]")


if __name__ == "__main__":
    unittest.main()
