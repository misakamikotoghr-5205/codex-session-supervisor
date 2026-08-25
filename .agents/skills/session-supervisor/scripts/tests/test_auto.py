#!/usr/bin/env python3
"""Prove auto mode self-wakes and never hard-sleeps 10 minutes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.act import ActRequest, ActResult  # noqa: E402
from adapters.auto import (  # noqa: E402
    FALLBACK_DELAY_SECONDS,
    HEALTHY_DELAY_SECONDS,
    LIVE_DELAY_SECONDS,
    AutoTickRequest,
    ScheduleRequest,
    cadence,
    run_tick,
    schedule_next,
)


class AutoModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for key in (
            "SUPERVISOR_WAKE_HOOK",
            "SUPERVISOR_HOST",
            "CURSOR_API_KEY",
            "GROK_BOT",
            "CLAUDECODE",
            "CLAUDE_CODE",
        ):
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        self.tmp.cleanup()
        os.environ.pop("SUPERVISOR_WAKE_HOOK", None)
        os.environ.pop("SUPERVISOR_HOST", None)
        os.environ.pop("CURSOR_API_KEY", None)

    def test_cadence_is_live_not_ten_minutes(self) -> None:
        self.assertEqual(cadence("stuck", "paused"), LIVE_DELAY_SECONDS)
        self.assertEqual(cadence("blocked", "idle"), LIVE_DELAY_SECONDS)
        self.assertLessEqual(LIVE_DELAY_SECONDS, 120)
        self.assertEqual(cadence("healthy", "running"), HEALTHY_DELAY_SECONDS)
        self.assertLess(HEALTHY_DELAY_SECONDS, FALLBACK_DELAY_SECONDS)
        self.assertEqual(FALLBACK_DELAY_SECONDS, 600)

    def test_auto_schedules_next_tick(self) -> None:
        slept = []

        def sleeper(seconds):
            slept.append(seconds)

        result = schedule_next(
            ScheduleRequest(
                mode="auto",
                host="cursor-cloud",
                verdict="stuck",
                status="paused",
                run_id="run-1",
            ),
            sleeper=sleeper,
        )
        self.assertEqual(result.mode, "auto")
        self.assertEqual(result.action, "scheduled")
        self.assertEqual(result.backend, "cursor-subscribe-timer")
        self.assertEqual(result.host_tool, "subscribe_timer")
        self.assertEqual(result.delay_seconds, LIVE_DELAY_SECONDS)
        self.assertEqual(result.slept_seconds, 0)
        self.assertEqual(slept, [])

    def test_does_not_hard_sleep_ten_minutes(self) -> None:
        with patch.object(time, "sleep", side_effect=AssertionError("must not sleep")):
            auto = schedule_next(
                ScheduleRequest(mode="auto", host="cursor-cloud", status="paused")
            )
            fallback = schedule_next(
                ScheduleRequest(mode="auto", host="codex", status="running")
            )
        self.assertEqual(auto.slept_seconds, 0)
        self.assertEqual(fallback.action, "fallback")
        self.assertEqual(fallback.delay_seconds, FALLBACK_DELAY_SECONDS)
        self.assertEqual(fallback.slept_seconds, 0)
        self.assertIn("Do not sleep()", fallback.reason)

    def test_manual_is_one_tick_and_stop(self) -> None:
        dest = self.root / "run-manual"
        dest.mkdir()
        called = {"act": 0}

        def act_fn(request: ActRequest) -> ActResult:
            called["act"] += 1
            return ActResult(
                action="sent",
                reason="nudge",
                backend="test",
                kind=request.kind,
                id=request.id,
                status=request.status,
                payload_summary="nudge",
            )

        result = run_tick(
            AutoTickRequest(
                mode="manual",
                host="cursor-cloud",
                kind="cursor-cloud",
                id="bc-1",
                status="paused",
                verdict="stuck",
                message="Continue",
                run_dir=str(dest),
                run_id="run-manual",
            ),
            act_fn=act_fn,
        )
        self.assertEqual(called["act"], 1)
        self.assertEqual(result.schedule.action, "stopped")
        self.assertEqual(result.schedule.mode, "manual")
        self.assertEqual(result.schedule.delay_seconds, 0)
        self.assertFalse((dest / "PENDING_WAKE.json").is_file())
        self.assertIn("manual mode", (dest / "SCHEDULE.md").read_text(encoding="utf-8"))

    def test_paused_worker_resumes_on_auto_tick(self) -> None:
        dest = self.root / "run-auto"
        dest.mkdir()
        seen: list[ActRequest] = []

        def act_fn(request: ActRequest) -> ActResult:
            seen.append(request)
            return ActResult(
                action="sent",
                reason="resumed paused worker",
                backend="cursor-cloud-api",
                kind=request.kind,
                id=request.id,
                status=request.status,
                payload_summary="resume",
            )

        result = run_tick(
            AutoTickRequest(
                mode="auto",
                host="cursor-cloud",
                kind="cursor-cloud",
                id="bc-paused",
                status="paused",
                verdict="stuck",
                message="Resume the leftover work",
                run_dir=str(dest),
                run_id="run-auto",
            ),
            act_fn=act_fn,
        )
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].status, "paused")
        self.assertEqual(result.act.action, "sent")
        self.assertEqual(result.schedule.action, "scheduled")
        self.assertEqual(result.slept_seconds, 0)
        pending = json.loads((dest / "PENDING_WAKE.json").read_text(encoding="utf-8"))
        self.assertEqual(pending["tool"], "subscribe_timer")
        self.assertEqual(pending["delay_seconds"], LIVE_DELAY_SECONDS)
        log = (dest / "act-log.jsonl").read_text(encoding="utf-8")
        self.assertIn("sent", log)
        self.assertIn("paused", log)

    def test_cli_auto_vs_manual(self) -> None:
        dest = self.root / "cli"
        dest.mkdir()
        directives = dest / "DIRECTIVES.md"
        directives.write_text(
            "# Directives\n\n## What you should do next\n\n1. Continue\n",
            encoding="utf-8",
        )
        env = os.environ.copy()
        env.pop("SUPERVISOR_WAKE_HOOK", None)
        auto = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "auto_tick.py"),
                "--mode",
                "auto",
                "--host",
                "claude",
                "--kind",
                "workspace-only",
                "--status",
                "paused",
                "--verdict",
                "stuck",
                "--directives",
                str(directives),
                "--json",
            ],
            env=env,
            text=True,
        )
        auto_payload = json.loads(auto)
        self.assertEqual(auto_payload["schedule"]["action"], "scheduled")
        self.assertEqual(auto_payload["schedule"]["host_tool"], "/loop")
        self.assertEqual(auto_payload["slept_seconds"], 0)
        self.assertLess(auto_payload["schedule"]["delay_seconds"], 600)
        manual = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "auto_tick.py"),
                "--mode",
                "manual",
                "--host",
                "claude",
                "--kind",
                "workspace-only",
                "--status",
                "paused",
                "--directives",
                str(directives),
                "--json",
            ],
            env=env,
            text=True,
        )
        manual_payload = json.loads(manual)
        self.assertEqual(manual_payload["schedule"]["action"], "stopped")
        self.assertEqual(manual_payload["schedule"]["delay_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
