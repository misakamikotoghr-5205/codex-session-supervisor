# Session Supervisor

[English](README.md) | [中文](README.zh.md)

A **session-supervisor skill** for a **new conversation** that supervises **another in-progress task**.

It is host-agnostic. The same skill body works from Codex, Cursor, Claude Code, and Grok. Thin adapters discover transcripts; they do not change the supervisor loop.

It does not implement the main feature. It:

1. Runs a **high-volume** web search for papers and `SKILL.md` skills
2. Reads the other session (transcripts stay read-only)
3. Detects recoverable **nodes**, marks original files by citation, and writes one md per node
4. Maintains an **overview md** that indexes every node, paper, and skill — each with a **purpose**
5. Detects whether the main task is **stuck**
6. If stuck, reads the overview for a remedy first; only then expands the search
7. Helps the main conversation with **chores** (repro, isolate, directives, side-branch patch)
8. **ACT**: delivers `DIRECTIVES.md` into the other session and resumes it when paused/idle
9. Stays in **`auto`** mode: self-wakes for the next tick (not a 10-minute sleep)

This exists because the hosts do not ship a first-party “watch the other live session, log nodes, recover from markdown” skill.

## Install

Canonical skill body (do not fork it):

```text
.agents/skills/session-supervisor/
```

`./install.sh` copies that folder into the host skill paths (or links with `--mode link`).

```bash
./install.sh
./install.sh --project
./install.sh --project /path/to/repo --hosts cursor,claude
./install.sh --user --hosts grok
./install.sh --mode link
```

| Host | Project path | User path | Invoke |
|---|---|---|---|
| Codex | `.agents/skills/session-supervisor/` | `~/.agents/skills/` and `~/.codex/skills/` | `$session-supervisor` |
| Cursor | `.cursor/skills/session-supervisor/` | `~/.cursor/skills/` | `/session-supervisor` |
| Claude Code | `.claude/skills/session-supervisor/` | `~/.claude/skills/` | `/session-supervisor` |
| Grok Build | `.grok/skills/session-supervisor/` | `~/.grok/skills/` | `/session-supervisor` |

Grok does **not** auto-read project `.agents/skills`. Install `.grok/skills` (and `~/.grok/skills` for user-level). Never install to `~/.cursor/skills-cursor/`.

Restart the host after a user-level install.

## Use

Open a **new** conversation in the same workspace as the main task:

```text
Use session-supervisor to watch the other in-progress session.
Main session: <transcript path | session id | Cursor agent URL | "latest other session in this repo">
Goal: <one sentence>
Mode: auto (default; self-wake). Use manual for a one-tick drill.
```

Host-specific invocations:

- Codex: `Use $session-supervisor to watch the other in-progress session.`
- Cursor: `/session-supervisor` then the same prompt
- Claude Code: `/session-supervisor` then the same prompt
- Grok: `/session-supervisor` then the same prompt

The supervisor creates:

```text
.supervisor/<run-id>/
  TARGET.md
  OVERVIEW.md          # source of truth
  SEARCH_LOG.md
  FILE_INDEX.md        # original files marked without editing them
  DIRECTIVES.md        # notes for the main session when stuck
  act-log.jsonl        # every send/resume attempt (secrets redacted)
  PENDING_SEND.json    # when the host must call SendToAgent
  SCHEDULE.md          # auto / manual wake plan
  schedule-log.jsonl
  PENDING_WAKE.json    # subscribe_timer / /loop / routine
  nodes/N00X-*.md
  snapshots/<utc>.md
  chores/
```

`TARGET.md` kinds that are actually implemented:

`codex-rollout` | `cursor-cloud` | `cursor-local` | `grok-bot` | `claude-project` | `grok-build` | `workspace-only`

If no transcript is reachable, set `kind: workspace-only` and supervise from git / tests / progress files. Do not invent a session format.

## Session discovery

```text
scripts/list_sessions.py --kind auto|codex|cursor-cloud|cursor-local|grok-bot|claude|grok-build
scripts/snapshot_session.py --kind … --id … --path … --workspace … --out …
scripts/act_session.py --kind … --id … --status paused|idle|running --directives .supervisor/<run-id>/DIRECTIVES.md
scripts/auto_tick.py --mode auto|manual --host auto --kind … --id … --status … --verdict … --directives .supervisor/<run-id>/DIRECTIVES.md
```

Layouts and citations: [`.agents/skills/session-supervisor/references/session-adapters.md`](.agents/skills/session-supervisor/references/session-adapters.md).

| kind | Reads |
|---|---|
| `codex-rollout` | `~/.codex/sessions/**/rollout-*.jsonl` |
| `claude-project` | `~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl` |
| `cursor-local` | `~/.cursor/projects/*/agent-transcripts/` |
| `cursor-cloud` | MCP dumps under `/tmp/cursor/cloud-agent-transcripts/` |
| `grok-build` | `~/.grok/sessions/<urlencoded-cwd>/<id>/{summary.json,chat_history.jsonl,events.jsonl,subagents/}` |
| `grok-bot` | `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl` and other configured roots |
| `workspace-only` | git and working-tree evidence |

`--exclude-id` / `SUPERVISOR_SELF_ID` skip this supervisor session. `sand-subagent-*` is never treated as a main. `--workspace <worker-root>` ranks the matching session first so unrelated Codex rollouts do not hide a Grok Bot worker. Cursor Cloud MCP is only for a `bcId`; box / Grok Bot drills have none.

### Live nudge and resume (ACT)

Write `DIRECTIVES.md`, then:

```text
scripts/act_session.py --kind … --id … --status paused|idle|waiting|running --verdict stuck --directives .supervisor/<run-id>/DIRECTIVES.md
```

| When | Result |
|---|---|
| paused / idle / waiting / stuck / complete-but-unfinished | **send** / resume |
| still **running** (Cloud `CREATING`/`RUNNING`) | **queued** (`409`); do not busy-loop |
| workspace-only, missing `CURSOR_API_KEY`, CLI not on PATH | **unavailable**; keep `DIRECTIVES.md` |
| Grok Bot / Cursor local with no hook | **needs_host_tool** → call `SendToAgent` |

Enable Cloud follow-up with `CURSOR_API_KEY` (official `POST /v1/agents/{id}/runs`; Cloud MCP cannot send). Codex / Claude / Grok Build use documented headless resume on PATH (`codex exec resume`, `claude -p … --resume`, `grok -p … --resume`). Optional `SUPERVISOR_SEND_HOOK` for Grok Bot automation. Logs: `.supervisor/<run-id>/act-log.jsonl` (`who`, `kind`, `id`, redacted payload, result).

### Auto mode (实时监督)

**`auto` is the default.** That is what makes live supervision run without Hengrui coming back. Each tick snapshots, checks stuck, nudges/resumes a paused worker, persists, then **self-wakes**. It does not `sleep()` for 10 minutes.

| Host | Turn auto on |
|---|---|
| Cursor Cloud | `subscribe_timer` with `delaySeconds` (then end the turn) |
| Cursor IDE | `/loop` |
| Claude Code | `/loop 1m …` or CronCreate |
| Grok Build | `/loop 90s …` or `scheduler_create` |
| Grok Bot | create a **routine**, or `SUPERVISOR_WAKE_HOOK` |
| Codex | no official CLI timer — hook or 10-minute **fallback record** only |

Cadence: **90s** when stuck/paused, **180s** when healthy. **`manual`** is one tick and stop (drills). Details: [references/auto-mode.md](.agents/skills/session-supervisor/references/auto-mode.md).

If `Read()` refuses `/home/box/agent-data/agent-transcripts`, still run the Python scripts. If those also cannot read the file, use `--kind workspace-only --workspace <worker-root>`. Persist under `.supervisor/<run-id>/` even when the worker tree is not a git repo. Do not require `cursor/session-supervisor-<run-id>`.

`validate_overview.py --strict-search-counts` is **tick 1 only**, after the 24-query sweep. A fresh template must pass without that flag.

Prove listing locally:

```bash
python3 .agents/skills/session-supervisor/scripts/tests/test_adapters.py
python3 .agents/skills/session-supervisor/scripts/tests/test_act.py
python3 .agents/skills/session-supervisor/scripts/tests/test_auto.py
python3 .agents/skills/session-supervisor/scripts/tests/run_dry_run.py
```

## Rules the skill enforces

- **24 distinct queries** on the first tick (8 papers, 8 skills, 8 adjacent). A handful of searches is a failed tick.
- Every kept paper and skill has a purpose: `diagnose`, `algorithm`, `eval`, `harness`, `recovery`, `tooling`, `architecture`, or `negative`.
- Main-session rollouts and transcripts are **read-only**.
- Original source files are **cited in FILE_INDEX.md**, not annotated in place.
- Stuck recovery order: **overview → expand search → chore → ACT**.
- Chores go on a side branch or into `DIRECTIVES.md`. ACT delivers that note and may resume the other session. The supervisor does not take over the feature.

## Layout

```text
.agents/skills/session-supervisor/   # canonical body
.cursor/skills/session-supervisor/   # copy or link
.claude/skills/session-supervisor/   # copy or link
.grok/skills/session-supervisor/     # copy or link
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md
    read-only-contract.md
    session-adapters.md
    auto-mode.md
    node-detection.md
    stuck-detection.md
    chore-help.md
  templates/
  scripts/
    init_run.sh
    list_sessions.py
    snapshot_session.py
    act_session.py
    auto_tick.py
    fingerprint_progress.py
    validate_overview.py
    adapters/
    tests/
```

## License

MIT
