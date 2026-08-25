# Observe + directed act

The supervisor may **observe** the main session and **nudge / resume** it. It may not **become** the implementer.

## What stays read-only

Allowed:

- Read Codex rollout JSONL under `$CODEX_HOME/sessions` or `~/.codex/sessions`
- Read Claude Code JSONL under `$CLAUDE_CONFIG_DIR/projects` or `~/.claude/projects`
- Read Cursor local transcripts under `~/.cursor/projects/*/agent-transcripts/`
- Read Grok Bot / agent-data JSONL when those roots exist
- Read official Grok Build session dirs under `$GROK_HOME/sessions` or `~/.grok/sessions`
- Read Cursor Cloud dumps produced by `batch-fetch-details`
- Read git history, diffs, working tree, tests, logs
- Read the main session's own `progress.md` / `.agent/` / plan files
- Write supervisor artifacts under `.supervisor/<run-id>/`
- **Deliver** `DIRECTIVES.md` into the main session (ACT) when a documented backend can send
- **Resume / continue** a paused, idle, or waiting main session with that directive
- **Self-wake this supervisor** in `auto` mode via a documented host timer (`subscribe_timer`, `/loop`, CronCreate, Grok `/loop` / routine, or `SUPERVISOR_WAKE_HOOK`)
- Write `UNDERSTANDING.md`, `ROUTE.md`, `LEDGER.md`, and `store.sqlite` under `.supervisor/<run-id>/`

Forbidden:

- Edit or truncate a rollout / transcript file
- Become the implementer: do not rewrite the main feature, do not open the worker TUI as yourself (`codex resume` / `claude --resume` / `grok -r` **as this process**)
- Overwrite the main session's plan, contract, or progress files
- Force-push the main session's branch
- Interrupt a **running** turn unless the user asked and the host has a documented interrupt. Cursor Cloud follow-up while RUNNING is `409`; queue and wait, do not busy-loop
- `sleep()` this conversation for 10 minutes. Auto mode reschedules and ends the turn. 10 minutes is a fallback interval to record, not a hard wait.

## How to find the main session

Prefer the id or transcript path the user gave. Otherwise discover with:

```text
scripts/list_sessions.py --kind auto --workspace <worker-root> --exclude-id <self>
```

Match on extracted cwd / workspace path, first user intent, recent mtime, and **not** this supervisor conversation. Unrelated Codex rollouts are noise. Cursor Cloud MCP is only for a `bcId` / agent URL. Adapter layouts and citations: [session-adapters.md](session-adapters.md).

The host `Read()` tool may refuse `/home/box/agent-data/agent-transcripts`. Use the Python scripts. If those also cannot read the file, set `kind: workspace-only`.

### Codex CLI (`codex-rollout`)

```text
$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl
```

Sub-agent rollouts are separate files. Treat them as children of the main session, not as a second main task.

ACT: `codex exec resume <session-id> <directive>` (documented non-interactive). Not `codex resume` as the supervisor TUI.

### Claude Code (`claude-project`)

```text
~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl
```

Official docs: transcripts are JSONL; the exact entry format is internal. Read `type` / `sessionId` / `cwd` / `message` only.

ACT: `claude -p <directive> --resume <id>` (documented headless). Not interactive `claude --resume` as this conversation.

### Cursor local (`cursor-local`)

```text
~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl
```

Plus any extra roots in `SUPERVISOR_CURSOR_TRANSCRIPT_ROOTS`. Do not assume a single absolute path.

ACT: host tool `SendToAgent` when the supervisor is on a box that has it. No public HTTP send API.

### Cursor / Grok Bot local (`grok-bot`)

One known extra layout (not the only Cursor path):

```text
/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl
```

Lines are `{role, message.content[text|tool_use|tool_result]}`. Skip `[SAND_HIDDEN_PROMPT]`. Exclude `sand-subagent-*` and this supervisor id (`--exclude-id` / `SUPERVISOR_SELF_ID`). Also `$HOME/agent-data/agent-transcripts` and `SUPERVISOR_GROK_AGENT_ROOTS`. Extract cwd from `<user_info>` / `Workspace Path`. `grok-bot-cursor-transcript` is an alias, not a separate kind.

ACT: resume means send the next instruction into that chat with **SendToAgent** (the drill path). Optional `SUPERVISOR_SEND_HOOK`. Do not use the unofficial `:1340` gateway. There is no `bcId`.

### Cursor Cloud (`cursor-cloud`)

If Cloud MCP tools exist:

1. `run-info` — this supervisor run (exclude it)
2. `list-cloud-agents` — other runs in the same environment or repo
3. `batch-fetch-details` with transcripts/events — read via a subagent, never dump a huge transcript into context
4. Point `scripts/snapshot_session.py --path` at the dump under `/tmp/cursor/cloud-agent-transcripts/`

ACT: official Cloud Agents API `POST /v1/agents/{id}/runs` with `CURSOR_API_KEY`. MCP has **no** follow-up tool. If status is `RUNNING` / `CREATING`, do not send; a follow-up returns `409 agent_busy`. Wait or queue. Resume a paused/idle/finished run by posting a new run on the same agent.

### Grok Build (`grok-build`)

```text
~/.grok/sessions/<urlencoded-cwd>/<id>/summary.json
~/.grok/sessions/<urlencoded-cwd>/<id>/chat_history.jsonl
~/.grok/sessions/<urlencoded-cwd>/<id>/events.jsonl
~/.grok/sessions/<urlencoded-cwd>/<id>/subagents/
```

`updates.jsonl` is an optional extra cited by grok-build/txcript. Discover only those cited files. If they are absent, do not invent a Grok format.

ACT: `grok -p <directive> --resume <id>` (documented headless). Not interactive `grok --resume` / `grok -r` as this conversation.

### Shared workspace fallback (`workspace-only`)

Use this when no transcript is reachable, the file is unreadable, or the worker tree is not a git repo:

- recent working-tree files by mtime (git is optional)
- `progress.md` / `.agent/` / notes if present
- test output and logs
- `git log` / `git status` only when the tree actually is a repo

Say so in `TARGET.md`. Persist under `.supervisor/<run-id>/` only. ACT: no send API — write `DIRECTIVES.md` and record `unavailable`.

## Snapshot rules

Each tick writes a new file:

```text
.supervisor/<run-id>/snapshots/<utc>.md
```

Include:

- Session id / path / URL
- Last user text (truncated)
- Last assistant actions (tool names + outcomes, not full payloads)
- Errors
- Files touched since the previous snapshot
- Git head, dirty files, last commit message
- Fingerprint from `scripts/fingerprint_progress.py`

Redact:

- `auth.json`, `.env`, tokens, cookies, private keys
- Absolute home paths that include usernames when publishing
- Customer data the main session happened to print

## TARGET.md

Write once, update if the target changes:

```markdown
# Target

- kind: codex-rollout | cursor-cloud | cursor-local | grok-bot | claude-project | grok-build | workspace-only
- id:
- path_or_url:
- cwd:
- first_user_intent:
- excluded_self_ids:
- act_backend: cursor-cloud-api | send-to-agent | codex-exec-resume | claude-print-resume | grok-print-resume | none
- act_last: sent | queued | needs_host_tool | unavailable | skipped
- mode: auto | manual
- schedule_host: auto | cursor-cloud | cursor | claude | grok-build | grok-bot | codex
- identified_at:
```

If identification is uncertain, list candidates and stop for one clarification. Do not supervise two mains at once.
