---
name: session-supervisor
description: Open a NEW conversation to supervise another in-progress coding-agent task (Codex, Cursor, Claude Code, Grok). High-volume search, read the other session, write overview markdown, ACT (nudge/resume), then stay in auto mode so the supervisor self-wakes. Do not use for ordinary single-session coding. Do not become the implementer.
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
5. **Search first, and search a lot.** Before judging nodes or stuckness, run the mandatory search sweep in [references/search-protocol.md](references/search-protocol.md). A handful of queries is a failure.
6. **Every paper and every skill must be logged with a purpose.** No bare links.
7. **Mark original files by citation, not by mutating them.** Record path + node + purpose in the file index. Do not insert comments into the main task's source unless a stuck-chore explicitly requires it.
8. **Recover from the overview before searching again.** If stuck, read `OVERVIEW.md` first. Expand the web search only after the overview has no usable remedy.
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
IDENTIFY -> SEARCH -> SNAPSHOT -> NODES -> OVERVIEW -> STUCK? -> RECOVER -> CHORE -> ACT -> PERSIST -> SCHEDULE
```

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

### 2. Mandatory first search

Read [references/search-protocol.md](references/search-protocol.md) and execute the **initial sweep** before node writing.

Minimum for the first tick:

- **24 distinct queries** (not 24 tabs of the same query)
- **8 paper queries** (arXiv, Semantic Scholar, Papers with Code, ACL/OpenReview as relevant)
- **8 skill queries** (GitHub `SKILL.md`, awesome-agent-skills, agentskills.io, Tessl, Codex/Cursor/Claude/Grok skill repos)
- **8 adjacent queries** (failure modes, recovery, architecture, similar tools, evaluation)

Log every query and every kept result in `.supervisor/<run-id>/SEARCH_LOG.md` using [templates/SEARCH_LOG.md](templates/SEARCH_LOG.md). Each kept paper and skill needs: title, url, one-line summary, **purpose**, and which node or risk it serves.

### 3. Read-only snapshot

Run `scripts/snapshot_session.py --kind auto --id <id> --path <path> --workspace <worker-root> --out .supervisor/<run-id>/snapshots/<utc>.md`. `--workspace` may be a tree that is not a git repo. Omit `--path` or pass an unreadable transcript to get workspace-only evidence. The snapshot must contain:

- Last user intent (or workspace progress notes when the transcript is unreadable)
- Last assistant actions
- Tool errors
- Files touched
- Git fingerprint **or** an explicit "not a git repo" note
- Whether the transcript/working tree grew since the previous snapshot

Do not quote secrets. Redact tokens, keys, and auth files.

### 4. Detect nodes and mark original files

Read [references/node-detection.md](references/node-detection.md).

A **node** is a recoverable unit of work: a milestone, a blocker, a decision, a verified change, or a failed attempt. Split when the goal, files, or failure mode change.

For each node:

1. Assign `N###` (stable id).
2. Write `.supervisor/<run-id>/nodes/N###-<slug>.md` from [templates/NODE.md](templates/NODE.md).
3. List every original file that belongs to the node, with a purpose tag (`implements`, `reproduces`, `tests`, `configures`, `documents`, `blocked-by`).
4. Append those file rows to `.supervisor/<run-id>/FILE_INDEX.md`.
5. Link the node from `OVERVIEW.md`.

Update nodes on later ticks; do not invent a new id for the same work.

### 5. Write the overview

`OVERVIEW.md` is the source of truth. Create or update `.supervisor/<run-id>/OVERVIEW.md` from [templates/OVERVIEW.md](templates/OVERVIEW.md).

It must contain:

- Main-session identity and current status
- Goal and success criteria
- Table of every node, with a link to its md
- Table of every paper, each with **purpose**
- Table of every skill, each with **purpose**
- Known blockers and tried remedies
- Next supervisor action

After writing, run `scripts/validate_overview.py`. On tick 1 only, after the 24-query sweep, also pass `--strict-search-counts`. Do not pass that flag on a fresh template or later ticks.

### 6. Detect stuck

Read [references/stuck-detection.md](references/stuck-detection.md) and run `scripts/fingerprint_progress.py`.

Treat the main task as **stuck** when two or more signals fire, or one hard signal fires:

- Fingerprint unchanged across two supervisor ticks
- Same error repeating
- Same tool/command looping
- Transcript grows but artifacts/tests/git do not
- Worker only reports "still working" with no evidence
- Waiting on a secret, permission, or missing file with no alternative attempted

Write the verdict into `OVERVIEW.md` (`healthy` / `slow` / `stuck` / `blocked` / `complete`).

### 7. Recover

If `healthy` or `slow` **and the worker is still running**: update overview, do not touch the main tree, skip ACT send, go to schedule.

If the worker is **paused / idle / waiting**, or the verdict is `stuck` / `blocked` / complete-but-unfinished:

1. Read `OVERVIEW.md` and the relevant node md files in full.
2. Search the paper and skill tables for a remedy whose purpose matches the blocker.
3. If a remedy exists, apply it as a **chore** (next step).
4. If no remedy exists, run the **expansion sweep** in the search protocol (at least 16 new queries), then update overview, then chore.
5. Always continue to ACT so the other session is nudged or resumed.

Never expand search before reading the overview.

### 8. Chores for the main conversation

Read [references/chore-help.md](references/chore-help.md).

Allowed when stuck: isolate a failing test, write a repro, gather logs, draft a patch on a **side branch**, write `DIRECTIVES.md`, install a missing skill into `.supervisor/`.

Forbidden: rewriting the main feature, force-pushing, closing the main session, opening the worker TUI as yourself.

### 9. Act — deliver the directive and resume

Read [references/session-adapters.md](references/session-adapters.md#act-live-nudge-and-resume).

1. Write or update `.supervisor/<run-id>/DIRECTIVES.md` (blocker, next steps, what not to redo). Do not dump `OVERVIEW.md`.
2. Run:

```text
scripts/act_session.py --kind <kind> --id <id> --status <running|paused|idle|waiting|finished> --verdict <stuck|…> --directives .supervisor/<run-id>/DIRECTIVES.md --workspace <worker-root>
```

3. **Send fires** when the worker is paused / idle / waiting / stuck / blocked, or finished / complete-but-unfinished (`--verdict complete`). `--force` nudges a healthy idle worker. A healthy/slow **finished** worker is skipped.
4. **Wait / queue** when the worker is still **running**. Cursor Cloud follow-up while RUNNING is `409 agent_busy`. Log it and stop. Do not busy-loop.
5. If the result is `needs_host_tool` (`SendToAgent` for Grok Bot / Cursor local), call that host tool with the id and the nudge from `PENDING_SEND.json`, then append the outcome to `act-log.jsonl`.
6. If the result is `unavailable` (no API / missing `CURSOR_API_KEY` / CLI not on PATH / workspace-only), keep `DIRECTIVES.md` and say so in `TARGET.md` / `OVERVIEW.md`.

Enable Cloud follow-up with `CURSOR_API_KEY` (official `POST /v1/agents/{id}/runs`). Codex / Claude / Grok Build use documented headless resume CLIs on PATH. Grok Bot resume **is** SendToAgent, not `codex resume`.

### 10. Persist and schedule (auto vs manual)

Read [references/auto-mode.md](references/auto-mode.md).

1. Update `OVERVIEW.md`, `SEARCH_LOG.md`, node files, `FILE_INDEX.md`, `act-log.jsonl`, and `schedule-log.jsonl` under `.supervisor/<run-id>/`.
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
- Search counts this tick (queries / papers kept / skills kept)
- Nodes added or updated
- Stuck verdict and why
- Whether you used an overview remedy or had to expand search
- Chores done, if any
- ACT result (sent / queued / needs_host_tool / unavailable) and backend
- Path to `OVERVIEW.md`

## Stop conditions

Stop supervising when the main task is `complete`, the user cancels, or you cannot identify a main session after one clarification. In `auto` mode, cancel the host wake (`unsubscribe` / `/loop` stop / delete the routine) when you stop.
