# Read-only contract

The supervisor may **observe** the main session. It may not **become** the main session.

## What "read-only" means

Allowed:

- Read Codex rollout JSONL under `$CODEX_HOME/sessions` or `~/.codex/sessions`
- Read Cursor transcripts produced by `batch-fetch-details`
- Read git history, diffs, working tree, tests, logs
- Read the main session's own `progress.md` / `.agent/` / plan files
- Write supervisor artifacts under `.supervisor/<run-id>/`

Forbidden:

- Edit or truncate a rollout / transcript file
- `codex resume <main-session-id>` to continue as the worker
- Overwrite the main session's plan, contract, or progress files
- Force-push the main session's branch
- Send a follow-up into a still-running Cloud Agent unless the user explicitly asks (a running agent returns busy / 409)

## How to find the main session

Prefer the id the user gave. Otherwise discover.

### Codex CLI

```text
$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl
```

Use `scripts/list_sessions.py`. Match on:

1. `session_meta.cwd` equals the workspace
2. First user message matches the task
3. File is still growing (mtime) or recently grew
4. The session is **not** this supervisor conversation

Sub-agent rollouts are separate files. Treat them as children of the main session, not as a second main task.

### Cursor Cloud

If Cloud MCP tools exist:

1. `run-info` — this supervisor run (exclude it)
2. `list-cloud-agents` — other runs in the same environment or repo
3. `batch-fetch-details` with transcripts/events — read via a subagent, never dump a huge transcript into context

### Shared workspace fallback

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

- kind: codex-rollout | cursor-cloud | workspace-only
- id:
- path_or_url:
- cwd:
- first_user_intent:
- excluded_self_ids:
- identified_at:
```

If identification is uncertain, list candidates and stop for one clarification. Do not supervise two mains at once.
