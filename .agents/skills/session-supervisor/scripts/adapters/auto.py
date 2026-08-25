"""Auto mode: self-wake the supervisor. Never sleep() this turn.

Cited wake paths (do not invent a scheduler):

- Cursor Cloud: MCP `subscribe_timer` (cursor-subscriptions) with
  delaySeconds. Recurring by default. Re-arming the same name is a no-op;
  unsubscribe first if the delay changes. Then end the turn.
- Cursor IDE: `/loop` when that host skill exists. Local sleep-shell loops
  are not reliable; do not `sleep()` here.
- Claude Code: `/loop <interval>` or tools CronCreate / CronList /
  CronDelete (https://code.claude.com/docs/en/scheduled-tasks). Min 1m.
- Grok Build: `/loop [interval] [prompt]` or `scheduler_create`
  (xai-org/grok-build background-tasks). Interval min 60s.
- Grok Bot: conversational **routines** (docs.x.ai/grok-bot). No public
  HTTP schedule API.
- Codex: official CLI reference has no /loop or timer. Do not invent one.
  SUPERVISOR_WAKE_HOOK or the 10-minute fallback record only.

10 minutes is a fallback interval to write down when no host can wake us.
It is not a sleep() inside this conversation.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .act import ActRequest, ActResult, act, actor_who, append_act_log, payload_summary
from .common import collapse, redact

LIVE_DELAY_SECONDS = 90
HEALTHY_DELAY_SECONDS = 180
FALLBACK_DELAY_SECONDS = 600

LIVE_VERDICTS = {"stuck", "blocked", "paused", "idle", "waiting", "complete"}
LIVE_STATUSES = {
    "paused",
    "idle",
    "waiting",
    "stuck",
    "blocked",
    "error",
    "finished",
    "complete",
    "exited",
    "cancelled",
    "expired",
}

HOST_ALIASES = {
    "auto": "auto",
    "hook": "hook",
    "cursor-cloud": "cursor-cloud",
    "cursor": "cursor",
    "cursor-local": "cursor",
    "claude": "claude",
    "claude-project": "claude",
    "claude-code": "claude",
    "grok-build": "grok-build",
    "grok": "grok-build",
    "grok-bot": "grok-bot",
    "codex": "codex",
    "codex-rollout": "codex",
    "none": "none",
}


@dataclass
class ScheduleRequest:
    mode: str = "auto"
    host: str = "auto"
    verdict: str = ""
    status: str = ""
    run_id: str = ""
    run_dir: str = ""
    prompt: str = ""
    dry_run: bool = False


@dataclass
class ScheduleResult:
    mode: str
    action: str
    backend: str
    delay_seconds: int
    slept_seconds: int
    host_tool: str
    reason: str
    who: str = "supervisor"
    prompt: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AutoTickRequest:
    mode: str = "auto"
    host: str = "auto"
    kind: str = "workspace-only"
    id: str = ""
    status: str = ""
    verdict: str = ""
    message: str = ""
    workspace: str = ""
    run_id: str = ""
    run_dir: str = ""
    growing: bool = False
    dry_run: bool = False


@dataclass
class AutoTickResult:
    mode: str
    act: ActResult | None
    schedule: ScheduleResult
    slept_seconds: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "act": self.act.to_dict() if self.act else None,
            "schedule": self.schedule.to_dict(),
            "slept_seconds": self.slept_seconds,
        }


RunFn = Callable[[list[str], dict[str, str] | None, float], tuple[int, str, str]]


def resolve_mode(raw: str) -> str:
    key = (raw or "auto").strip().lower()
    if key in {"manual", "once", "one-shot", "drill"}:
        return "manual"
    return "auto"


def resolve_host(raw: str) -> str:
    key = (raw or "auto").strip().lower()
    if key not in HOST_ALIASES:
        raise SystemExit(f"unknown supervisor host: {raw}")
    return HOST_ALIASES[key]


def cadence(verdict: str = "", status: str = "") -> int:
    """Live when stuck/paused; looser when healthy. Never a 10-minute hard gate."""
    v = (verdict or "").strip().lower().replace(" ", "_").replace("-", "_")
    s = (status or "").strip().lower().replace(" ", "_").replace("-", "_")
    if v in LIVE_VERDICTS or s in LIVE_STATUSES:
        return LIVE_DELAY_SECONDS
    return HEALTHY_DELAY_SECONDS


def default_tick_prompt(run_id: str = "") -> str:
    label = run_id or "current"
    return (
        f"Auto tick for session-supervisor run {label}. "
        "Do not wait for the user. Do not sleep this turn. "
        "Snapshot the main session, detect stuck, ACT (nudge or resume if "
        "paused/idle/waiting/stuck), persist, reschedule the next auto tick, "
        "and end the turn."
    )


def infer_host() -> str:
    explicit = os.environ.get("SUPERVISOR_HOST", "").strip()
    if explicit:
        return resolve_host(explicit)
    if os.environ.get("SUPERVISOR_WAKE_HOOK", "").strip():
        return "hook"
    if os.environ.get("CURSOR_AGENT") or os.environ.get("CURSOR_CONVERSATION_ID"):
        if os.environ.get("CURSOR_API_KEY") or Path("/tmp/cursor").exists():
            return "cursor-cloud"
        return "cursor"
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE"):
        return "claude"
    if os.environ.get("GROK_HOME") or os.environ.get("GROK_BOT"):
        return "grok-build" if not os.environ.get("GROK_BOT") else "grok-bot"
    return "none"


def describe_backend(host: str) -> tuple[str, str, str]:
    """Return (backend, host_tool, citation)."""
    if host == "hook" or os.environ.get("SUPERVISOR_WAKE_HOOK", "").strip():
        return "wake-hook", "SUPERVISOR_WAKE_HOOK", "optional local ticker hook"
    if host == "cursor-cloud":
        return (
            "cursor-subscribe-timer",
            "subscribe_timer",
            "Cursor Cloud MCP cursor-subscriptions subscribe_timer (delaySeconds)",
        )
    if host == "cursor":
        return "cursor-loop", "/loop", "Cursor /loop skill when present; do not sleep() here"
    if host == "claude":
        return (
            "claude-loop",
            "/loop",
            "Claude Code /loop or CronCreate (code.claude.com/docs/en/scheduled-tasks)",
        )
    if host == "grok-build":
        return (
            "grok-loop",
            "/loop",
            "Grok Build /loop or scheduler_create (xai-org/grok-build background-tasks)",
        )
    if host == "grok-bot":
        return (
            "grok-routine",
            "routine",
            "Grok Bot routines (docs.x.ai/grok-bot). No public HTTP schedule API",
        )
    if host == "codex":
        return (
            "none",
            "",
            "Codex CLI has no shipped scheduler in the official reference",
        )
    return "none", "", "no documented self-wake on this host"


def interval_token(delay_seconds: int, host: str) -> str:
    if host == "claude":
        minutes = max(1, (delay_seconds + 59) // 60)
        return f"{minutes}m"
    if host == "grok-build":
        if delay_seconds % 60 == 0:
            return f"{delay_seconds}s" if delay_seconds < 120 else f"{delay_seconds // 60}m"
        return f"{max(60, delay_seconds)}s"
    return str(delay_seconds)


def schedule_next(
    request: ScheduleRequest,
    runner: RunFn | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> ScheduleResult:
    # sleeper is accepted so tests can prove we never call it.
    _ = sleeper or time.sleep
    mode = resolve_mode(request.mode)
    who = actor_who()
    prompt = request.prompt or default_tick_prompt(request.run_id)
    if mode == "manual":
        return ScheduleResult(
            mode="manual",
            action="stopped",
            backend="none",
            delay_seconds=0,
            slept_seconds=0,
            host_tool="",
            reason="manual mode: one tick and stop (drills). No self-wake.",
            who=who,
            prompt=prompt,
        )

    host = resolve_host(request.host)
    if host == "auto":
        host = infer_host()
    delay = cadence(request.verdict, request.status)
    backend, host_tool, citation = describe_backend(host)
    hook = os.environ.get("SUPERVISOR_WAKE_HOOK", "").strip()
    extra: dict[str, Any] = {
        "host": host,
        "citation": citation,
        "interval": interval_token(delay, host),
    }

    if hook:
        extra["hook"] = hook
        if request.dry_run:
            return ScheduleResult(
                mode="auto",
                action="scheduled",
                backend="wake-hook",
                delay_seconds=delay,
                slept_seconds=0,
                host_tool="SUPERVISOR_WAKE_HOOK",
                reason="dry-run; would run SUPERVISOR_WAKE_HOOK (no sleep)",
                who=who,
                prompt=prompt,
                extra=extra,
            )
        if runner is None:
            from .act import run_cmd

            runner = run_cmd
        code, out, err = runner(
            [hook, str(delay), request.run_id or "run"],
            {"SUPERVISOR_WAKE_PROMPT": prompt, "SUPERVISOR_WAKE_DELAY": str(delay)},
            30,
        )
        if code == 0:
            return ScheduleResult(
                mode="auto",
                action="scheduled",
                backend="wake-hook",
                delay_seconds=delay,
                slept_seconds=0,
                host_tool="SUPERVISOR_WAKE_HOOK",
                reason=collapse(out or "wake hook accepted", 240),
                who=who,
                prompt=prompt,
                extra=extra,
            )
        return ScheduleResult(
            mode="auto",
            action="unavailable",
            backend="wake-hook",
            delay_seconds=delay,
            slept_seconds=0,
            host_tool="SUPERVISOR_WAKE_HOOK",
            reason=collapse(redact(err or out or f"hook exit {code}"), 240),
            who=who,
            prompt=prompt,
            extra=extra,
        )

    if backend == "none":
        return ScheduleResult(
            mode="auto",
            action="fallback",
            backend="none",
            delay_seconds=FALLBACK_DELAY_SECONDS,
            slept_seconds=0,
            host_tool="",
            reason=(
                f"{citation}. Record a {FALLBACK_DELAY_SECONDS}s fallback interval "
                "only. Do not sleep() this turn. Use SUPERVISOR_WAKE_HOOK if you "
                "have a real ticker."
            ),
            who=who,
            prompt=prompt,
            extra=extra,
        )

    return ScheduleResult(
        mode="auto",
        action="scheduled",
        backend=backend,
        delay_seconds=delay,
        slept_seconds=0,
        host_tool=host_tool,
        reason=(
            f"Self-wake via {host_tool} in {delay}s ({citation}). "
            "Call that host tool, then end the turn. Do not sleep()."
        ),
        who=who,
        prompt=prompt,
        extra=extra,
    )


def write_pending_wake(path: Path, result: ScheduleResult) -> None:
    if result.action != "scheduled" or not result.host_tool or result.backend == "wake-hook":
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "tool": result.host_tool,
        "backend": result.backend,
        "delay_seconds": result.delay_seconds,
        "interval": result.extra.get("interval"),
        "prompt": result.prompt,
        "once": False,
        "name": f"session-supervisor-{result.extra.get('run_id') or 'tick'}",
        "note": (
            "Re-arming Cursor subscribe_timer with the same name is a no-op. "
            "Unsubscribe first if the delay changed."
        ),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_schedule_md(path: Path, result: ScheduleResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "# Supervisor schedule",
                "",
                f"- mode: {result.mode}",
                f"- action: {result.action}",
                f"- backend: {result.backend}",
                f"- host_tool: {result.host_tool or 'none'}",
                f"- delay_seconds: {result.delay_seconds}",
                f"- slept_seconds: {result.slept_seconds}",
                f"- who: {result.who}",
                f"- reason: {result.reason}",
                "",
                "Auto mode self-wakes. Do not `sleep()` this conversation.",
                "",
            ]
        ),
        encoding="utf-8",
    )


def append_schedule_log(path: Path, result: ScheduleResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "who": result.who,
        "mode": result.mode,
        "action": result.action,
        "result": result.action,
        "backend": result.backend,
        "host_tool": result.host_tool,
        "delay_seconds": result.delay_seconds,
        "slept_seconds": result.slept_seconds,
        "reason": redact(result.reason),
        "payload_summary": payload_summary(result.prompt),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=True) + "\n")


def persist_schedule(run_dir: Path, result: ScheduleResult) -> None:
    result.extra.setdefault("run_id", run_dir.name)
    write_schedule_md(run_dir / "SCHEDULE.md", result)
    append_schedule_log(run_dir / "schedule-log.jsonl", result)
    if result.action == "scheduled" and result.host_tool and result.backend != "wake-hook":
        write_pending_wake(run_dir / "PENDING_WAKE.json", result)


def run_tick(
    request: AutoTickRequest,
    act_fn: Callable[..., ActResult] = act,
    runner: RunFn | None = None,
    sleeper: Callable[[float], None] | None = None,
) -> AutoTickResult:
    """One supervisor tick: ACT (resume paused), then schedule or stop.

    Does not snapshot (that is the skill step) and does not sleep().
    """
    act_result: ActResult | None = None
    if request.kind and (request.id or request.kind == "workspace-only"):
        act_result = act_fn(
            ActRequest(
                kind=request.kind,
                id=request.id,
                status=request.status,
                message=request.message
                or "Continue the assigned task. Do not rewrite the main feature.",
                workspace=request.workspace,
                growing=request.growing,
                dry_run=request.dry_run,
                verdict=request.verdict,
            )
        )
    schedule = schedule_next(
        ScheduleRequest(
            mode=request.mode,
            host=request.host,
            verdict=request.verdict,
            status=request.status,
            run_id=request.run_id,
            run_dir=request.run_dir,
            dry_run=request.dry_run,
        ),
        runner=runner,
        sleeper=sleeper,
    )
    if request.run_dir:
        dest = Path(request.run_dir)
        persist_schedule(dest, schedule)
        if act_result is not None:
            append_act_log(
                dest / "act-log.jsonl",
                ActRequest(
                    kind=request.kind,
                    id=request.id,
                    status=request.status,
                    message=request.message,
                    verdict=request.verdict,
                ),
                act_result,
            )
    return AutoTickResult(
        mode=resolve_mode(request.mode),
        act=act_result,
        schedule=schedule,
        slept_seconds=0,
    )
