"""Deliver a supervisor directive into the main session.

Discovery stays read-only. This module is the ACT step: write DIRECTIVES.md,
then send/resume when a documented backend can deliver. The supervisor still
does not become the implementer.

Cited send/resume paths (do not invent):

- Cursor Cloud: POST https://api.cursor.com/v1/agents/{id}/runs
  (Cloud Agents API). 409 agent_busy while CREATING/RUNNING.
  Cloud MCP in this pack has no follow-up tool.
- Grok Bot / Cursor local: host tool SendToAgent (drill). No public HTTP API.
  Optional SUPERVISOR_SEND_HOOK. The unofficial :1340 gateway is not used.
- Codex: `codex exec resume <session-id> <prompt>` (non-interactive).
  Not `codex resume` as this process becoming the worker TUI.
- Claude Code: `claude -p <prompt> --resume <id>` (documented headless).
  Not interactive `claude --resume` as the supervisor.
- Grok Build: `grok -p <prompt> --resume <id>` (documented headless).
  Not interactive `grok -r` as the supervisor.
- workspace-only: no send API.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .common import collapse, redact, resolve_kind

BUSY_STATUSES = {
    "running",
    "creating",
    "not_yet_started",
    "waiting_for_background_work",
    "busy",
}

RESUMABLE_STATUSES = {
    "paused",
    "idle",
    "waiting",
    "finished",
    "error",
    "cancelled",
    "expired",
    "complete",
    "stuck",
    "blocked",
    "exited",
}

NUDGE_HEADINGS = (
    "## Blocker",
    "## What you should do next",
    "## What you should not redo",
)


@dataclass
class ActRequest:
    kind: str
    id: str
    status: str = ""
    message: str = ""
    workspace: str = ""
    growing: bool = False
    force: bool = False
    interrupt: bool = False
    dry_run: bool = False
    verdict: str = ""
    intent: str = ""


@dataclass
class ActResult:
    action: str
    reason: str
    backend: str
    kind: str
    id: str
    status: str
    payload_summary: str
    who: str = "supervisor"
    http_status: int | None = None
    host_tool: str = ""
    argv: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


HttpFn = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, str]]
RunFn = Callable[[list[str], dict[str, str] | None, float], tuple[int, str, str]]


def normalize_status(raw: str) -> str:
    return (raw or "").strip().lower().replace(" ", "_").replace("-", "_")


def classify_status(status: str, growing: bool = False) -> str:
    key = normalize_status(status)
    if key in BUSY_STATUSES:
        return "busy"
    if key in RESUMABLE_STATUSES:
        return "resumable"
    if growing:
        return "busy"
    return "idle"


def extract_nudge(directives: str, path: str = "") -> str:
    text = directives or ""
    chunks: list[str] = []
    if text.strip():
        lines = text.splitlines()
        current = ""
        buf: list[str] = []
        for line in lines + ["## "]:
            if line.startswith("## "):
                if current in NUDGE_HEADINGS and buf:
                    body = "\n".join(buf).strip()
                    if body and body != "-":
                        chunks.append(f"{current}\n{body}")
                current = line.strip()
                buf = []
            else:
                buf.append(line)
    if not chunks:
        nudge = "Continue the assigned task. Do not rewrite the main feature from scratch."
    else:
        nudge = "This is a supervisor directive. You remain the implementer.\n\n" + "\n\n".join(chunks)
    if path:
        nudge += f"\n\nRead the full note at {path}. Do not treat this as a new product spec."
    return nudge.strip()


def payload_summary(message: str) -> str:
    return collapse(redact(message), 240)


def actor_who() -> str:
    return os.environ.get("SUPERVISOR_SELF_ID", "").strip() or "supervisor"


def safe_argv(argv: list[str], message: str = "") -> list[str]:
    """Log argv without the nudge body or secrets."""
    out: list[str] = []
    for item in argv[:8]:
        if message and item == message:
            out.append("[nudge]")
        else:
            out.append(collapse(item, 80))
    return out


def decide(request: ActRequest) -> ActResult | None:
    """Return a skip/queue result if we must not send. None means send/resume is allowed."""
    kind = resolve_kind(request.kind)
    summary = payload_summary(request.message)
    cls = classify_status(request.status, request.growing)
    status = normalize_status(request.status)
    verdict = normalize_status(request.verdict)
    who = actor_who()

    def gate(action: str, reason: str) -> ActResult:
        return ActResult(
            action=action,
            reason=reason,
            backend="gate",
            kind=kind,
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
        )

    if request.intent == "record":
        return gate("recorded", "on-route: record only; do not pause or rewrite the feature")
    if cls == "busy" and not request.interrupt:
        return gate(
            "queued",
            "main session is still running; do not hijack mid-turn (Cloud 409 / busy)",
        )
    if request.force or request.intent == "pause":
        return None
    # paused / idle / waiting always resume; unknown + not growing classifies as idle
    if status in {"paused", "idle", "waiting", "stuck", "blocked", "error"} or cls == "idle":
        return None
    # finished / complete-but-unfinished: resume unless the overview says it succeeded
    if status in {"finished", "complete", "exited", "cancelled", "expired"}:
        if verdict in {"healthy", "slow"}:
            return gate(
                "skipped",
                "worker finished and verdict is healthy/slow; pass --force to nudge",
            )
        return None
    if verdict in {"stuck", "blocked", "paused", "idle", "waiting", "complete"}:
        return None
    return gate("skipped", "no idle/paused/stuck trigger; pass --force to nudge anyway")


def http_json(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: float,
) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace") if exc.fp else str(exc)
        return int(exc.code), detail


def run_cmd(
    argv: list[str],
    env: dict[str, str] | None,
    timeout: float,
    cwd: str | None = None,
) -> tuple[int, str, str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    workdir = cwd if cwd and Path(cwd).is_dir() else None
    try:
        proc = subprocess.run(
            argv,
            env=merged,
            cwd=workdir,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return 127, "", f"command not found: {argv[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    return proc.returncode, proc.stdout, proc.stderr


def _unavailable(request: ActRequest, backend: str, reason: str, host_tool: str = "") -> ActResult:
    return ActResult(
        action="unavailable",
        reason=reason,
        backend=backend,
        kind=resolve_kind(request.kind),
        id=request.id,
        status=request.status,
        payload_summary=payload_summary(request.message),
        who=actor_who(),
        host_tool=host_tool,
    )


def send_cursor_cloud(request: ActRequest, http: HttpFn = http_json) -> ActResult:
    key = os.environ.get("CURSOR_API_KEY", "").strip()
    if not key:
        return _unavailable(
            request,
            "cursor-cloud-api",
            "CURSOR_API_KEY missing. Official send is POST /v1/agents/{id}/runs. Cloud MCP has no follow-up tool.",
        )
    base = os.environ.get("CURSOR_API_BASE", "https://api.cursor.com").rstrip("/")
    url = f"{base}/v1/agents/{request.id}/runs"
    body = json.dumps({"prompt": {"text": request.message}}).encode("utf-8")
    if request.dry_run:
        return ActResult(
            action="sent",
            reason="dry-run; would POST Cloud Agents follow-up run",
            backend="cursor-cloud-api",
            kind="cursor-cloud",
            id=request.id,
            status=request.status,
            payload_summary=payload_summary(request.message),
            who=actor_who(),
            extra={"url": url, "dry_run": True},
        )
    code, detail = http(
        "POST",
        url,
        {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
        body,
        30,
    )
    summary = payload_summary(request.message)
    who = actor_who()
    if code == 409:
        return ActResult(
            action="queued",
            reason="409 agent_busy; wait for the current run to finish, do not busy-loop",
            backend="cursor-cloud-api",
            kind="cursor-cloud",
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
            http_status=409,
        )
    if 200 <= code < 300:
        return ActResult(
            action="sent",
            reason="Cloud Agents follow-up run accepted",
            backend="cursor-cloud-api",
            kind="cursor-cloud",
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
            http_status=code,
        )
    return ActResult(
        action="unavailable",
        reason=collapse(redact(detail), 240) or f"HTTP {code}",
        backend="cursor-cloud-api",
        kind="cursor-cloud",
        id=request.id,
        status=request.status,
        payload_summary=summary,
        who=who,
        http_status=code,
    )


def send_host_tool(request: ActRequest, tool: str, runner: RunFn = run_cmd) -> ActResult:
    hook = os.environ.get("SUPERVISOR_SEND_HOOK", "").strip()
    kind = resolve_kind(request.kind)
    summary = payload_summary(request.message)
    who = actor_who()
    if hook:
        argv = [hook, kind, request.id]
        logged = safe_argv(argv, request.message)
        if request.dry_run:
            return ActResult(
                action="sent",
                reason=f"dry-run; would run SUPERVISOR_SEND_HOOK for {tool}",
                backend="send-hook",
                kind=kind,
                id=request.id,
                status=request.status,
                payload_summary=summary,
                who=who,
                host_tool=tool,
                argv=logged,
                extra={"dry_run": True},
            )
        code, out, err = runner(argv, {"SUPERVISOR_ACT_MESSAGE": request.message}, 60)
        if code == 0:
            return ActResult(
                action="sent",
                reason=collapse(out or f"{tool} via SUPERVISOR_SEND_HOOK", 240),
                backend="send-hook",
                kind=kind,
                id=request.id,
                status=request.status,
                payload_summary=summary,
                who=who,
                host_tool=tool,
                argv=logged,
            )
        return ActResult(
            action="unavailable",
            reason=collapse(redact(err or out or f"hook exit {code}"), 240),
            backend="send-hook",
            kind=kind,
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
            host_tool=tool,
            argv=logged,
        )
    return ActResult(
        action="needs_host_tool",
        reason=(
            f"No public send API. On a Grok Bot / Cursor box host, call {tool} "
            f"with this agent id. Do not use the unofficial :1340 gateway."
        ),
        backend="host-tool",
        kind=kind,
        id=request.id,
        status=request.status,
        payload_summary=summary,
        who=who,
        host_tool=tool,
    )


def send_cli(
    request: ActRequest,
    argv: list[str],
    backend: str,
    runner: RunFn = run_cmd,
) -> ActResult:
    kind = resolve_kind(request.kind)
    summary = payload_summary(request.message)
    who = actor_who()
    logged = safe_argv(argv, request.message)
    if request.dry_run:
        return ActResult(
            action="sent",
            reason=f"dry-run; would run {' '.join(logged)}",
            backend=backend,
            kind=kind,
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
            argv=logged,
            extra={"dry_run": True},
        )
    if runner is run_cmd and not shutil.which(argv[0]):
        return _unavailable(request, backend, f"{argv[0]} not on PATH; delivery skipped")
    if runner is run_cmd:
        code, out, err = run_cmd(argv, None, 120, cwd=request.workspace or None)
    else:
        code, out, err = runner(argv, None, 120)
    if code == 0:
        return ActResult(
            action="sent",
            reason=collapse(out or "cli resume accepted", 240),
            backend=backend,
            kind=kind,
            id=request.id,
            status=request.status,
            payload_summary=summary,
            who=who,
            argv=logged,
        )
    return ActResult(
        action="unavailable",
        reason=collapse(redact(err or out or f"exit {code}"), 240),
        backend=backend,
        kind=kind,
        id=request.id,
        status=request.status,
        payload_summary=summary,
        who=who,
        argv=logged,
    )


def act(
    request: ActRequest,
    http: HttpFn = http_json,
    runner: RunFn = run_cmd,
) -> ActResult:
    kind = resolve_kind(request.kind)
    request.kind = kind
    gated = decide(request)
    if gated:
        return gated
    if kind == "workspace-only" or not request.id:
        return _unavailable(
            request,
            "none",
            "No send/resume API for this target. DIRECTIVES.md is the delivery.",
        )
    if kind == "cursor-cloud":
        return send_cursor_cloud(request, http=http)
    if kind in {"grok-bot", "cursor-local"}:
        return send_host_tool(request, "SendToAgent", runner=runner)
    if kind == "codex-rollout":
        return send_cli(
            request,
            ["codex", "exec", "resume", request.id, request.message],
            "codex-exec-resume",
            runner=runner,
        )
    if kind == "claude-project":
        return send_cli(
            request,
            ["claude", "-p", request.message, "--resume", request.id],
            "claude-print-resume",
            runner=runner,
        )
    if kind == "grok-build":
        return send_cli(
            request,
            ["grok", "-p", request.message, "--resume", request.id],
            "grok-print-resume",
            runner=runner,
        )
    return _unavailable(request, "none", f"no act backend for kind {kind}")


def append_act_log(path: Path, request: ActRequest, result: ActResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "who": result.who or actor_who(),
        "kind": result.kind,
        "id": result.id,
        "status": result.status,
        "verdict": request.verdict,
        "action": result.action,
        "result": result.action,
        "backend": result.backend,
        "reason": redact(result.reason),
        "payload_summary": result.payload_summary,
        "http_status": result.http_status,
        "host_tool": result.host_tool,
        "argv": safe_argv(result.argv, request.message),
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=True) + "\n")


def write_pending_send(path: Path, result: ActResult, message: str) -> None:
    if result.action != "needs_host_tool":
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "tool": result.host_tool,
                "id": result.id,
                "kind": result.kind,
                "message": message,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
