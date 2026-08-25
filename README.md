# Session Supervisor

[English](README.md) | [中文](README.zh.md)

A **session-supervisor skill** for a **new conversation** that supervises **another in-progress task**.

It is host-agnostic. The same skill body works from Codex, Cursor, Claude Code, and Grok. Thin adapters discover transcripts; they do not change the supervisor loop.

It is an objective bystander. It does not implement the main feature. It:

1. Reads the **full** main-session history (not a tail snapshot)
2. Writes `UNDERSTANDING.md` with tagged claims
3. Fills a **local SQLite db** to a hard floor of **500 papers + 500 skills**
4. Writes `ROUTE.md`, then records on-route or **pauses at the next node** on deviate
5. Changes/rollbacks **db-first**, then web; recurring problems raise the search quota
6. Keeps a tagged master `LEDGER.md` and split node mds (progress + pros/cons)
7. **ACT**: pause / nudge / resume. Never becomes the implementer
8. Stays in **`auto`** mode: self-wakes for the next tick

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
  UNDERSTANDING.md     # objective full-history reading
  ROUTE.md             # milestones + floor progress
  LEDGER.md            # master tagged index
  store.sqlite         # papers, skills, claims, milestones
  DIRECTIVES.md        # pause / nudge notes
  act-log.jsonl
  PENDING_SEND.json
  SCHEDULE.md
  schedule-log.jsonl
  PENDING_WAKE.json
  nodes/<id>.md        # split: progress, pros, cons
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
scripts/act_session.py --kind … --id … --status paused|idle|running --intent pause|nudge|record --directives .supervisor/<run-id>/DIRECTIVES.md
scripts/auto_tick.py --mode auto|manual --host auto --kind … --id … --status … --verdict … --directives .supervisor/<run-id>/DIRECTIVES.md
scripts/spine.py history|fill|route|align|change|ledger --run-dir .supervisor/<run-id>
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

The first-phase floor is **500 papers + 500 skills** in `store.sqlite` (batched across arXiv, OpenAlex, Semantic Scholar, GitHub `SKILL.md`, skills.sh, and claudskills; remaining counts go in `ROUTE.md`). Later ticks resume page offsets. Recurring problems raise the query budget. Do not invent rows. `validate_overview.py --strict-search-counts` is leftover and must not be used on a fresh template.

Prove listing locally:

```bash
python3 .agents/skills/session-supervisor/scripts/tests/test_adapters.py
python3 .agents/skills/session-supervisor/scripts/tests/test_act.py
python3 .agents/skills/session-supervisor/scripts/tests/test_auto.py
python3 .agents/skills/session-supervisor/scripts/tests/test_spine.py
python3 .agents/skills/session-supervisor/scripts/tests/run_dry_run.py
```

## Rules the skill enforces

- **Full history first**, then `UNDERSTANDING.md`.
- **500 papers + 500 skills** in `store.sqlite`. Gaps are logged, not padded.
- On-route: record only. Deviate: **pause at the next node**.
- Change/rollback: **local db first**, then web. Recurring problems raise the quota.
- Master `LEDGER.md` is the tagged index. Split node mds hold progress + pros/cons.
- The supervisor does not take over the feature.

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
    spine.md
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
    spine.py
    fingerprint_progress.py
    validate_overview.py
    adapters/
    tests/
```

## License

MIT
