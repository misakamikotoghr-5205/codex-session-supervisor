---
name: session-supervisor
description: Open a NEW conversation to supervise another in-progress coding-agent task (Codex, Cursor, Claude Code, Grok). High-volume search for papers and skills, read the other session read-only, detect nodes, write per-node and overview markdown, detect stuck states, recover from the overview, then do unblocking chores. Do not use for ordinary single-session coding.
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

1. **New conversation only.** Do not become the main implementer. Do not resume the main session as yourself.
2. **Read the main session read-only.** Never edit its rollout/transcript. Never rewrite its plan files in place.
3. **Supervisor writes go under `.supervisor/<run-id>/` only**, except when the main task is stuck and you are doing an allowed chore (see [references/chore-help.md](references/chore-help.md)).
4. **Search first, and search a lot.** Before judging nodes or stuckness, run the mandatory search sweep in [references/search-protocol.md](references/search-protocol.md). A handful of queries is a failure.
5. **Every paper and every skill must be logged with a purpose.** No bare links.
6. **Mark original files by citation, not by mutating them.** Record path + node + purpose in the file index. Do not insert comments into the main task's source unless a stuck-chore explicitly requires it.
7. **Recover from the overview before searching again.** If stuck, read `OVERVIEW.md` first. Expand the web search only after the overview has no usable remedy.

## Inputs to collect immediately

If the user did not give these, infer what you can, then ask only for what blocks you:

- Main session id, transcript path, Cursor `bcId` / agent URL, Claude session id, Grok session dir, or "latest other session in this repo"
- Workspace / repo root the main session is working in
- Goal of the main task, in one sentence if known
- How often to re-check (default 10 minutes)

Then run `scripts/init_run.sh` and `scripts/list_sessions.py`.

## Operating loop

Every supervisor tick must follow this order. Do not skip ahead.

```text
IDENTIFY -> SEARCH -> SNAPSHOT -> NODES -> OVERVIEW -> STUCK? -> RECOVER -> CHORE -> PERSIST -> WAIT
```

### 1. Identify the main session

Read [references/read-only-contract.md](references/read-only-contract.md) and [references/session-adapters.md](references/session-adapters.md).

Run `scripts/list_sessions.py --kind auto`. Adapters cover:

- Codex: `$CODEX_HOME/sessions` or `~/.codex/sessions/**/rollout-*.jsonl` (`codex-rollout`). Sub-rollouts are children. Pass `--exclude-id` for this supervisor session.
- Claude Code: `~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl` (`claude-project`)
- Cursor local: `~/.cursor/projects/*/agent-transcripts/` plus extra roots (`cursor-local`)
- Cursor / Grok Bot local: `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl` among others (`grok-bot`). Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*`.
- Cursor Cloud: MCP `list-cloud-agents` then `batch-fetch-details`, then snapshot the dump (`cursor-cloud`). Never follow-up a still-running agent.
- Grok Build: `~/.grok/sessions/<urlencoded-cwd>/<id>/{summary.json,chat_history.jsonl,events.jsonl,subagents/}` (`grok-build`). Do not `grok -r` / `grok --resume` the main session.
- Shared workspace: git log, working tree, existing `progress.md` / `.agent/` / `.supervisor/` (`workspace-only`)

Write the chosen target into `.supervisor/<run-id>/TARGET.md`. If several candidates exist, pick the one that matches the user's repo and is still active. If no transcript is reachable, set `kind: workspace-only` and say so. Never snapshot this supervisor session as if it were the main session.

### 2. Mandatory first search

Read [references/search-protocol.md](references/search-protocol.md) and execute the **initial sweep** before node writing.

Minimum for the first tick:

- **24 distinct queries** (not 24 tabs of the same query)
- **8 paper queries** (arXiv, Semantic Scholar, Papers with Code, ACL/OpenReview as relevant)
- **8 skill queries** (GitHub `SKILL.md`, awesome-agent-skills, agentskills.io, Tessl, Codex/Cursor/Claude/Grok skill repos)
- **8 adjacent queries** (failure modes, recovery, architecture, similar tools, evaluation)

Log every query and every kept result in `.supervisor/<run-id>/SEARCH_LOG.md` using [templates/SEARCH_LOG.md](templates/SEARCH_LOG.md). Each kept paper and skill needs: title, url, one-line summary, **purpose**, and which node or risk it serves.

### 3. Read-only snapshot

Run `scripts/snapshot_session.py --kind auto --id <id> --path <path> --workspace <repo> --out .supervisor/<run-id>/snapshots/<utc>.md` (omit `--path` for workspace-only). The snapshot must contain:

- Last user intent
- Last assistant actions
- Tool errors
- Files touched
- Git fingerprint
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

If `healthy` or `slow`: update overview, do not touch the main tree, go to wait.

If `stuck` or `blocked`:

1. Read `OVERVIEW.md` and the relevant node md files in full.
2. Search the paper and skill tables for a remedy whose purpose matches the blocker.
3. If a remedy exists, apply it as a **chore** (next step).
4. If no remedy exists, run the **expansion sweep** in the search protocol (at least 16 new queries), then update overview, then chore.

Never expand search before reading the overview.

### 8. Chores for the main conversation

Read [references/chore-help.md](references/chore-help.md).

Allowed when stuck: isolate a failing test, write a repro, gather logs, draft a patch on a **side branch**, leave a `DIRECTIVES.md` the main session can read, install a missing skill into `.supervisor/` (not into the main session's prompts unless asked).

Forbidden unless the user explicitly says so: rewriting the main feature, force-pushing, closing the main session, `claude --resume` / `grok --resume` / `grok -r`, Grok Bot reply/interrupt, or a Cloud Agent follow-up while it is still running.

Prefer leaving `.supervisor/<run-id>/DIRECTIVES.md` for the main session over silently taking over.

### 9. Persist and wait

1. Update `OVERVIEW.md`, `SEARCH_LOG.md`, node files, `FILE_INDEX.md`.
2. Commit supervisor files on a supervisor branch if the user wants a durable record (`cursor/session-supervisor-<run-id>` or `supervisor/<run-id>`).
3. If a timer/subscription tool exists, schedule the next tick and end the turn. Otherwise, tell the user the next check time and stop. Do not busy-wait.

## Output the user should see each tick

- Which main session you are watching
- Search counts this tick (queries / papers kept / skills kept)
- Nodes added or updated
- Stuck verdict and why
- Whether you used an overview remedy or had to expand search
- Chores done, if any
- Path to `OVERVIEW.md`

## Stop conditions

Stop supervising when the main task is `complete`, the user cancels, or you cannot identify a main session after one clarification.
