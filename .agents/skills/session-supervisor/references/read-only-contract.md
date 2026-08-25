# Read-only contract

The supervisor may **observe** the main session. It may not **become** the main session.

## What "read-only" means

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

Forbidden:

- Edit or truncate a rollout / transcript file
- Resume the main session as yourself (`codex resume`, `claude --resume`, `grok --resume`, Cursor follow-up)
- Overwrite the main session's plan, contract, or progress files
- Force-push the main session's branch
- Send a follow-up into a still-running Cloud Agent unless the user explicitly asks (a running agent returns busy / 409). Observe only.

## How to find the main session

Prefer the id the user gave. Otherwise discover with `scripts/list_sessions.py`. Match on cwd, first user intent, recent mtime, and **not** this supervisor conversation. Adapter layouts and citations: [session-adapters.md](session-adapters.md).

### Codex CLI (`codex-rollout`)

```text
$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl
```

Sub-agent rollouts are separate files. Treat them as children of the main session, not as a second main task.

### Claude Code (`claude-code`)

```text
~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl
```

Official docs: transcripts are JSONL; the exact entry format is internal. Read `type` / `sessionId` / `cwd` / `message` only.

### Cursor local (`cursor-local`)

```text
~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl
```

Plus any extra roots in `SUPERVISOR_CURSOR_TRANSCRIPT_ROOTS`. Do not assume a single absolute path.

### Cursor / Grok Bot local (`grok-agent`)

One known extra layout (not the only Cursor path):

```text
/home/box/agent-data/agent-transcripts/<agentId>/*.jsonl
```

Also `$HOME/agent-data/agent-transcripts` and `SUPERVISOR_GROK_AGENT_ROOTS`.

### Cursor Cloud (`cursor-cloud`)

If Cloud MCP tools exist:

1. `run-info` — this supervisor run (exclude it)
2. `list-cloud-agents` — other runs in the same environment or repo
3. `batch-fetch-details` with transcripts/events — read via a subagent, never dump a huge transcript into context
4. Point `scripts/snapshot_session.py --path` at the dump under `/tmp/cursor/cloud-agent-transcripts/`

If status is `RUNNING`, observe only. Never hijack.

### Grok Build (`grok-build`)

```text
~/.grok/sessions/<cwd-key>/<session-id>/summary.json
~/.grok/sessions/<cwd-key>/<session-id>/updates.jsonl
```

Discover only those cited files. If they are absent, do not invent a Grok format.

### Shared workspace fallback (`workspace-only`)

If no transcript is reachable, supervise from evidence:

- `git log --oneline --stat`
- `git status --short`
- existing progress files
- test output and logs

Say so in `TARGET.md`. Lack of a transcript is not permission to guess intent.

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

- kind: codex-rollout | cursor-cloud | cursor-local | claude-code | grok-build | grok-agent | workspace-only
- id:
- path_or_url:
- cwd:
- first_user_intent:
- excluded_self_ids:
- identified_at:
```

If identification is uncertain, list candidates and stop for one clarification. Do not supervise two mains at once.
