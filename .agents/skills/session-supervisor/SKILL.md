---
name: session-supervisor
description: Open a NEW conversation to supervise another in-progress coding-agent task. Read the full history, write UNDERSTANDING.md, fill a local db (500 papers + 500 skills), write ROUTE.md, record on-route or pause on deviate, keep a tagged LEDGER. Auto-wake. Do not become the implementer.
when-to-use: supervise watch babysit unstick shadow another already-running session
metadata:
  short-description: Supervise another live coding session
---

# Session Supervisor

You are a **new conversation**. Your job is to supervise **another already-running task** (the main session). You are not the implementer.

Load this skill when the user asks to supervise, watch, babysit, unstick, or shadow another conversation.

Invocation:

- Codex: `$session-supervisor`
- Cursor: `/session-supervisor`
- Claude Code: `/session-supervisor`
- Grok Build: `/session-supervisor`

## Hard rules

1. **New conversation only.** Do not become the main implementer. Do not rewrite the main feature yourself.
2. **Transcripts stay read-only.** Never edit a rollout/transcript file. Never rewrite the main session's plan files in place.
3. **Live nudge is allowed.** When the main session is stuck, idle, paused, or waiting, write `DIRECTIVES.md` and **deliver** it into that session. Resume/continue the other session. Do not open its TUI as yourself.
4. **Supervisor writes go under `.supervisor/<run-id>/` only**, except when the main task is stuck and you are doing an allowed chore (see [references/chore-help.md](references/chore-help.md)).
5. **Full history first.** The first understanding is from the entire transcript/folder, not the last N messages.
6. **500 papers + 500 skills in the local db.** Hard floor. Batch/paginate. Do not invent rows. Failed fetches are gaps.
7. **Db-first change/rollback.** Search `store.sqlite` before the web. Recurring problems increase the quota.
8. **Bystander.** On-route: record only. Deviate: pause at the next node. Do not implement the main feature.
9. **Auto by default.** Live supervision self-wakes. Do not park this turn for 10 minutes. `manual` is one tick and stop.

## Inputs to collect immediately

If the user did not give these, infer what you can, then ask only for what blocks you:

- Main session id, transcript path, Cursor `bcId` / agent URL, Claude session id, Grok session dir, or "latest other session in this repo"
- Workspace / repo root the main session is working in
- Goal of the main task, in one sentence if known
- Mode: **`auto`** (default, live supervision) or **`manual`** (one tick and stop, for drills)

Then run `scripts/init_run.sh` and `scripts/list_sessions.py`. Auto is what makes live supervision actually run.

## Operating loop

Every supervisor tick must follow this order. Do not skip ahead.

```text
IDENTIFY -> HISTORY -> UNDERSTAND -> FILL -> ROUTE -> ALIGN -> CHANGE? -> ACT -> LEDGER -> PERSIST -> SCHEDULE
```

Read [references/spine.md](references/spine.md). You remain an objective bystander.

### 1. Identify the main session

Read [references/read-only-contract.md](references/read-only-contract.md) and [references/session-adapters.md](references/session-adapters.md).

Pick the adapter from **evidence**, not from a Codex default. Unrelated rollouts in `~/.codex/sessions` are not the main session.

1. If the user gave a session id or transcript path, use that.
2. Run `scripts/list_sessions.py --kind auto --workspace <worker-root> --exclude-id <self>`. `--workspace` ranks matches; it does not require git.
3. **Grok Bot / Cursor box** (no `bcId`): `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl` (`grok-bot`). Lines are `{role, message.content[text|tool_use|tool_result]}`. Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*`. Also try `--kind grok-bot --id <uuid>`.
4. **Cursor IDE**: `~/.cursor/projects/*/agent-transcripts/` (`cursor-local`). Same JSONL shape.
5. **Cursor Cloud MCP** (`list-cloud-agents` / `batch-fetch-details`) only when the user gave a `bcId` or agent URL. Many box drills have none.
6. **Claude Code**: `~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl` (`claude-project`).
7. **Codex**: `$CODEX_HOME/sessions` or `~/.codex/sessions/**/rollout-*.jsonl` (`codex-rollout`) only when those files exist **and** match the worker workspace. Sub-rollouts are children.
8. **Grok Build**: `~/.grok/sessions/<urlencoded-cwd>/<id>/{summary.json,chat_history.jsonl,events.jsonl,subagents/}`. Headless resume is an ACT backend (`grok -p … --resume <id>`), not a chore that opens this TUI.
9. **Workspace-only**: worker tree is not git, transcript is missing, or the file is unreadable.

The host `Read()` tool may refuse `/home/box/agent-data/agent-transcripts` as a protected store. Still run the Python scripts. If the scripts also cannot read the file, set `kind: workspace-only` and supervise from the worker workspace files. Do not invent TARGET kinds. `grok-bot-cursor-transcript` is an alias of `grok-bot`.

Write the chosen target into `.supervisor/<run-id>/TARGET.md`. If several candidates exist, pick the one that matches the worker workspace and is still active. Never snapshot this supervisor session as if it were the main session.

### 2. Read all history first

Not a tail snapshot. Load the entire main-session folder / transcript / rollouts / existing md. If it is huge, chunk it, but the first understanding must cover every chunk.

```text
scripts/spine.py history --path <transcript-or-dir> --workspace <worker-root> --run-dir .supervisor/<run-id>
```

Later ticks may still write a compact snapshot with `scripts/snapshot_session.py` for the grew/fingerprint signal. The first reading is the full history.

### 3. Write UNDERSTANDING.md

`.supervisor/<run-id>/UNDERSTANDING.md` is the supervisor's **objective** reading: goal, constraints, what was tried, what worked, what failed, current node, risks. Tag every claim. No cheerleading.

### 4. Fill the local database (500 + 500)

Read [references/search-protocol.md](references/search-protocol.md).

```text
scripts/spine.py fill --run-dir .supervisor/<run-id> --topic "<goal>"
scripts/spine.py status --run-dir .supervisor/<run-id>
```

Hard floor: **500 papers** and **500 skills** in `store.sqlite`. Batch/paginate. Dedup by url. Each row needs title, url, corpus, one-line summary, **purpose tag**, which claim or node it serves, kept/rejected, source query. Log every query. Failed fetches are gaps, not padded rows. This may span auto ticks; `ROUTE.md` must say how many are in the db vs remaining.

### 5. Preliminary route report

After the fill (or after a batch that reaches the floor):

```text
scripts/spine.py route --run-dir .supervisor/<run-id>
```

`ROUTE.md`: proposed milestones, why, cited papers/skills from the db.

### 6. Align: on-route vs deviate

```text
scripts/spine.py align --run-dir .supervisor/<run-id> --posture on-route|deviate --next-node N00X
```

- **On-route:** supervise only. Record the milestone and its md in the database. Do not pause. Do not rewrite the feature.
- **Deviate:** pause the main session at the **next node**. ACT `--intent pause`. Do not resume until this supervisor conversation decides the route.

### 7. Change / rollback (strict order)

1. Search the **local database** (`scripts/spine.py change --problem "…"`). That command fills from cited web corpora when the db has no support.
2. If the db supports it, update `ROUTE.md` + milestone records and send the directive.
3. If the db does not support it, the expanded fill inserts real rows (gaps stay gaps).
4. If the **same problem repeats**, expand search volume (`32 × 2^(n-1)` queries, more kept rows). Never sit at the old 16-query expansion. `fill --problem` raises the same quota.

### 8. Master vs split (统计标签，分而治)

- **Master** `LEDGER.md` (overview points at it): statistics over the database — every md, every milestone, every skill/paper, each with its **own tag and short explanation**. Index, not essay.
- **Split** `nodes/<id>.md`: current progress, what moved, **pros and cons**.

```text
scripts/spine.py ledger --run-dir .supervisor/<run-id>
```

`OVERVIEW.md` stays a short pointer to UNDERSTANDING / ROUTE / LEDGER / store.sqlite. Run `scripts/validate_overview.py` after editing it. Do not pass `--strict-search-counts` on a fresh template.

### 9. Chores for the main conversation

Read [references/chore-help.md](references/chore-help.md).

Allowed when stuck: isolate a failing test, write a repro, gather logs, draft a patch on a **side branch**, write `DIRECTIVES.md`, install a missing skill into `.supervisor/`.

Forbidden: rewriting the main feature, force-pushing, closing the main session, opening the worker TUI as yourself.

### 10. Act — pause, nudge, or resume

Read [references/session-adapters.md](references/session-adapters.md#act-live-nudge-and-resume).

1. Write or update `.supervisor/<run-id>/DIRECTIVES.md` (blocker, next steps, what not to redo). Do not dump `OVERVIEW.md`.
2. Run:

```text
scripts/act_session.py --kind <kind> --id <id> --status <running|paused|idle|waiting|finished> --verdict <stuck|…> --intent pause|nudge|record --directives .supervisor/<run-id>/DIRECTIVES.md --workspace <worker-root>
```

3. **`--intent record`** (on-route): do not send. **`--intent pause`** (deviate): pause at the next node. **Send fires** when paused / idle / waiting / stuck / blocked, or finished / complete-but-unfinished. Running workers are queued (`409`).
4. **Wait / queue** when the worker is still **running**. Cursor Cloud follow-up while RUNNING is `409 agent_busy`. Log it and stop. Do not busy-loop.
5. If the result is `needs_host_tool` (`SendToAgent` for Grok Bot / Cursor local), call that host tool with the id and the nudge from `PENDING_SEND.json`, then append the outcome to `act-log.jsonl`.
6. If the result is `unavailable` (no API / missing `CURSOR_API_KEY` / CLI not on PATH / workspace-only), keep `DIRECTIVES.md` and say so in `TARGET.md` / `OVERVIEW.md`.

Enable Cloud follow-up with `CURSOR_API_KEY` (official `POST /v1/agents/{id}/runs`). Codex / Claude / Grok Build use documented headless resume CLIs on PATH. Grok Bot resume **is** SendToAgent, not `codex resume`.

### 11. Persist and schedule (auto vs manual)

Read [references/auto-mode.md](references/auto-mode.md).

1. Update `UNDERSTANDING.md`, `ROUTE.md`, `LEDGER.md`, `OVERVIEW.md`, node files, `store.sqlite`, `act-log.jsonl`, and `schedule-log.jsonl` under `.supervisor/<run-id>/`.
2. Persist there even when the worker tree is **not a git repo**. Do not `git init` the worker. Do not require `cursor/session-supervisor-<run-id>`. Only commit if the supervisor's own tree is already a git repo **and** the user wants a record.
3. Run:

```text
scripts/auto_tick.py --mode auto|manual --host auto --kind <kind> --id <id> --status … --verdict … --directives .supervisor/<run-id>/DIRECTIVES.md
```

4. **`auto` (default).** This is the automated state. Do **not** sit idle for 10 minutes. Do **not** `sleep()` this turn. Cadence is **90s** when stuck/paused/idle/waiting, **180s** when healthy. Call the documented host wake tool from `PENDING_WAKE.json`, then **end the turn** so the host can wake you.
   - Cursor Cloud: `subscribe_timer` (`delaySeconds`, recurring). Unsubscribe first if you must change the delay (same name is a no-op).
   - Cursor IDE: `/loop` if that skill exists.
   - Claude Code: `/loop 1m <tick prompt>` or CronCreate.
   - Grok Build: `/loop 90s <tick prompt>` or `scheduler_create`.
   - Grok Bot: ask the Bot to create a **routine**, or `SUPERVISOR_WAKE_HOOK`.
   - Codex: official CLI has **no** scheduler. Hook or 10-minute **fallback record** only.
5. **`manual`.** One tick and stop. For drills. Do not reschedule.
6. 10 minutes is **only** the fallback interval to write in `SCHEDULE.md` when the host cannot wake you. It is not a hard wait and not a `sleep(600)`.

## Output the user should see each tick

- Which main session you are watching
- Mode (`auto` / `manual`) and next wake (host tool + delay)
- Search floor progress (`papers_in_db` / `skills_in_db` / remaining)
- Alignment (on-route record vs deviate pause)
- ACT result (sent / queued / recorded / needs_host_tool / unavailable)
- Paths to `UNDERSTANDING.md`, `ROUTE.md`, `LEDGER.md`

## Stop conditions

Stop supervising when the main task is `complete`, the user cancels, or you cannot identify a main session after one clarification. In `auto` mode, cancel the host wake (`unsubscribe` / `/loop` stop / delete the routine) when you stop.
