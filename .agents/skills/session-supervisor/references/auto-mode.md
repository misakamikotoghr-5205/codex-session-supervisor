# Auto mode (automated state)

Live supervision is **`auto`** by default. Auto means **self-wake**, not a 10-minute `sleep()` in this conversation.

`manual` is one tick and stop (drills).

```text
scripts/auto_tick.py --mode auto|manual --host auto|cursor-cloud|cursor|claude|grok-build|grok-bot|codex --kind … --id … --status … --verdict … --directives .supervisor/<run-id>/DIRECTIVES.md
```

Each auto tick: snapshot → stuck? → ACT (nudge / resume paused) → persist → **reschedule** → end the turn. Do not wait for the user. Do not busy-wait.

## Cadence

| Worker | Delay |
|---|---|
| paused / idle / waiting / stuck / blocked / complete-but-unfinished | **90s** (1–2 minutes) |
| healthy / slow and still running | **180s** |
| no host can schedule a wake | **600s recorded only** — do not `sleep(600)` |

## How to turn auto on per host

Set `mode: auto` in `OVERVIEW.md` (the default). After ACT, run `scripts/auto_tick.py` and then call the host wake tool from `PENDING_WAKE.json`.

| Supervisor host | Documented wake | How to enable |
|---|---|---|
| Cursor Cloud | MCP `subscribe_timer` (`cursor-subscriptions`) with `delaySeconds` | Call `subscribe_timer` (`name=session-supervisor-<run-id>`, `once=false`, prompt from `PENDING_WAKE.json`). End the turn. Re-arming the same name is a no-op — unsubscribe first if the delay changed. |
| Cursor IDE | `/loop` when that skill exists | `/loop 90s` (or `3m` when healthy) plus the tick prompt. Do not start a local `sleep` shell as the scheduler. |
| Claude Code | `/loop` or `CronCreate` ([scheduled-tasks](https://code.claude.com/docs/en/scheduled-tasks)) | `/loop 1m <tick prompt>` (min 1 minute). Or CronCreate. Session must stay open / backgrounded. |
| Grok Build | `/loop` or `scheduler_create` (grok-build background-tasks) | `/loop 90s <tick prompt>` (min 60s). |
| Grok Bot | conversational **routines** ([docs](https://docs.x.ai/grok-bot/skills-routines-and-automations)) | Ask the Bot to create a routine for the tick prompt. No public HTTP schedule API. Optional `SUPERVISOR_WAKE_HOOK`. |
| Codex | none in the official CLI reference | Do not invent `codex /loop`. Use `SUPERVISOR_WAKE_HOOK` or accept the 10-minute **fallback record** and a human/external wake. |
| workspace-only / unknown | none | Same fallback. Keep `SCHEDULE.md`. |

Optional `SUPERVISOR_WAKE_HOOK` is a real local ticker you provide. The script calls `hook <delay_seconds> <run-id>` with `SUPERVISOR_WAKE_PROMPT` set. It still does not `sleep()`.

`SUPERVISOR_HOST` overrides `--host auto`.

## What auto is not

- Not `time.sleep(600)` in this turn
- Not a busy-loop that polls until the worker moves
- Not the supervisor becoming the implementer
- Not Codex `codex resume` as this TUI
