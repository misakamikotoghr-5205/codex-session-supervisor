# Session adapters

The supervisor loop is host-agnostic. These adapters only **discover** and **read** transcripts. They never write session files and never resume or follow-up into a live agent.

CLI:

```text
scripts/list_sessions.py --kind auto|codex|cursor-cloud|cursor-local|grok-bot|claude|grok-build
scripts/snapshot_session.py --kind … --id … --path … --workspace … --out …
```

If an adapter finds nothing, or the transcript is unreadable, write `kind: workspace-only` in `TARGET.md` and supervise from the worker tree (git optional). Lack of a transcript is not permission to guess intent.

Identify order: user id/path → `--workspace` rank → grok-bot / cursor-local JSONL → Cloud MCP only with a `bcId` → Codex only when those files match the workspace. Do not treat every `rollout-*.jsonl` as the main session.

## Implemented kinds

| kind | CLI alias | What it reads |
|---|---|---|
| `codex-rollout` | `codex` | `~/.codex/sessions/**/rollout-*.jsonl` |
| `cursor-cloud` | `cursor-cloud` | MCP dumps under `/tmp/cursor/cloud-agent-transcripts/` |
| `cursor-local` | `cursor-local` | `~/.cursor/projects/*/agent-transcripts/` plus extras |
| `grok-bot` | `grok-bot`, `grok-bot-cursor-transcript` | `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl` |
| `claude-project` | `claude` | `~/.claude/projects/<cwd-with-/-to-->/<uuid>.jsonl` |
| `grok-build` | `grok-build` | `~/.grok/sessions/<urlencoded-cwd>/<id>/{summary.json,chat_history.jsonl,events.jsonl,subagents/}` |
| `workspace-only` | `workspace-only` | working tree; git optional |

`--kind auto` runs every transcript adapter. The same file is not listed twice: agent-data paths are `grok-bot` on auto.

## Citations (do not invent formats)

### Codex

- OpenAI Codex rollout recorder: `~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl`
- Envelope: `type` + `payload` (`session_meta`, `event_msg`, `response_item`)
- Sub-rollouts (`source` object / `parent_thread_id`) are children, not a second main
- `sessions_root()` treats `CODEX_HOME` as either the home dir or the sessions dir. It does **not** use a `rollout-dummy` exists-check (that was just `home.exists()`)

### Claude Code (`claude-project`)

- Official: [Manage sessions](https://code.claude.com/docs/en/sessions.md) — `~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl` where `/` in cwd becomes `-`
- Entry format is internal. This adapter reads `type`, `sessionId`, `cwd`, `message.content` only
- Skills: `.claude/skills` and `~/.claude/skills`. Invoke `/session-supervisor`
- Do not `claude --resume` the main session as a chore

### Cursor local

- Standard IDE: `~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl`
- Lines: `{role, message.content[]}` plus `turn_ended`
- Skills: `.cursor/skills` and `~/.cursor/skills`. Never `~/.cursor/skills-cursor/`
- Invoke `/session-supervisor`

### Cursor / Grok Bot (`grok-bot`)

- Extra root (not the only Cursor path): `/home/box/agent-data/agent-transcripts/<id>/<id>.jsonl`
- JSONL: `{role, message.content[text|tool_use|tool_result]}`
- Skip `[SAND_HIDDEN_PROMPT]`
- Exclude `sand-subagent-*` and `--exclude-id` / `SUPERVISOR_SELF_ID`
- Extract cwd from `Workspace Path` / `<user_info>` so `--workspace` ranking works
- `Read()` may refuse this store; the Python adapter still tries. If it cannot read, list the id from the path and snapshot as workspace-only
- No public separate Grok Bot schema. If the roots are absent, use `workspace-only`
- Do not invent `grok-bot-cursor-transcript` as a TARGET kind; it aliases `grok-bot`

### Cursor Cloud

- MCP `list-cloud-agents` / `batch-fetch-details` write `/tmp/cursor/cloud-agent-transcripts/<datetime-id>/<bcId>/`
- Python reads dumps only. Never follow-up a still-running agent

### Grok Build

- Official: sessions under `~/.grok/sessions` / `$GROK_HOME/sessions`, keyed by cwd
- Files we accept because they are cited: `summary.json`, `chat_history.jsonl`, `events.jsonl`, `subagents/`
- `updates.jsonl` is an optional extra from xai-org/grok-build / txcript, not required
- Skills: `.grok/skills` and `~/.grok/skills`. **Grok does not auto-read project `.agents/skills`.** Official docs list `./.grok/skills/`, `~/.grok/skills/`, and user-level `~/.agents/skills/` only
- Invoke `/session-supervisor`. Do not `grok --resume` or `grok -r <main>`

## Flags

- `list_sessions.py --exclude-id` / `SUPERVISOR_SELF_ID` — never snapshot this supervisor as the main
- `--workspace <worker-root>` — rank sessions that mention that cwd first (Codex noise stays last)
- `--cwd-contains` — hard filter
- `--mains-only` — hide children
- `growing` — transcript mtime inside `--growing-window` (default 180s)
- `snapshot_session.py` writes files-touched, fingerprint, event_count/bytes, and `grew:` vs `--prev` or the previous file in `snapshots/`
- Persist under `.supervisor/<run-id>/` when the worker is not a git repo
