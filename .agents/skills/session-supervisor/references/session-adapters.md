# Session adapters

The supervisor loop is host-agnostic. These adapters only **discover** and **read** transcripts. They never write session files and never resume or follow-up into a live agent.

If an adapter finds nothing, write `kind: workspace-only` in `TARGET.md` and supervise from git / tests / progress files. Lack of a transcript is not permission to guess intent.

## Implemented kinds

| kind | What it reads | Discovery |
|---|---|---|
| `codex-rollout` | Codex rollout JSONL | `$CODEX_HOME/sessions` or `~/.codex/sessions/**/rollout-*.jsonl` |
| `claude-code` | Claude Code project JSONL | `$CLAUDE_CONFIG_DIR/projects` or `~/.claude/projects/**/*.jsonl` |
| `cursor-local` | Cursor IDE agent transcripts | `~/.cursor/projects/*/agent-transcripts/**/*.jsonl` plus extra roots |
| `cursor-cloud` | Dumps already written by Cloud MCP | `/tmp/cursor/cloud-agent-transcripts/<run>/<bcId>/` |
| `grok-build` | Official Grok Build session dirs | `$GROK_HOME/sessions` or `~/.grok/sessions/**/summary.json` |
| `grok-agent` | Grok Bot / agent-data JSONL | `/home/box/agent-data/agent-transcripts` and other configured roots |
| `workspace-only` | No transcript | git + working tree |

Scripts: `scripts/list_sessions.py`, `scripts/snapshot_session.py`.

Environment overrides used by tests and unusual layouts:

- `SUPERVISOR_FAKE_HOME` — pretend this is `$HOME` for Codex/Claude/Cursor/Grok paths
- `CLAUDE_CONFIG_DIR`, `GROK_HOME`, `CODEX_HOME` / `CODEX_SESSIONS_DIR`, `CURSOR_PROJECTS_DIR`
- `SUPERVISOR_CURSOR_TRANSCRIPT_ROOTS` — extra Cursor transcript trees (`os.pathsep`)
- `SUPERVISOR_GROK_AGENT_ROOTS` — extra Grok Bot transcript trees
- `SUPERVISOR_CLOUD_TRANSCRIPT_ROOT` — Cloud MCP dump root

## Citations (do not invent formats)

### Codex

- OpenAI Codex rollout recorder: sessions as JSONL at `~/.codex/sessions/YYYY/MM/DD/rollout-<ts>-<uuid>.jsonl`
- Record envelope: `type` + `payload`, including `session_meta`, `event_msg`, `response_item`

### Claude Code

- Official: [Manage sessions](https://code.claude.com/docs/en/sessions.md) stores transcripts as JSONL at `~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`. Non-alphanumeric path characters become `-`. `$CLAUDE_CONFIG_DIR` moves storage off `~/.claude`.
- Official warning: the **entry format is internal** and can change. This adapter only reads documented/widely observed fields: `type`, `sessionId`, `cwd`, `message.content` (`user` / `assistant` / `tool_use`).
- Skills install: official [Skills](https://code.claude.com/docs/en/skills) — project `.claude/skills/<name>/SKILL.md`, personal `~/.claude/skills/`, invoke `/skill-name`.

### Cursor local

- Cursor forum + parsers (`ctx-agent`, Agent Sessions, cursordump): `~/.cursor/projects/<encoded-cwd>/agent-transcripts/<uuid>/<uuid>.jsonl`
- Lines: `{"role":"user"|"assistant","message":{"content":[...]}}` and `{"type":"turn_ended",...}`
- User prompts often wrapped in `<user_query>`. Legacy flat `*.txt` is still scanned.
- Skills: official [Cursor Skills](https://cursor.com/docs/skills) — `.cursor/skills/`, `.agents/skills/`, invoke `/skill-name`.

`/home/box/agent-data/agent-transcripts/<agentId>/*.jsonl` is **one** extra layout used by Cursor / Grok Bot on Hengrui's machines. It is not hardcoded as the only Cursor path. That tree is scanned by `grok-agent`.

### Cursor Cloud

- MCP tools `list-cloud-agents` and `batch-fetch-details` (this environment). Fetch writes `/tmp/cursor/cloud-agent-transcripts/<datetime-id>/<bcId>/` including `index.json` and optional `transcript.json`.
- The Python adapter **does not** call MCP. The supervisor conversation uses MCP, then points `snapshot_session.py` at the dump.
- Never send a follow-up into a still-running Cloud agent (`RUNNING` / busy / 409). Read-only observe only.

### Grok Build

- Official CLI docs: sessions are stored under `~/.grok/sessions`, keyed by working directory. `$GROK_HOME` (default `~/.grok`) is the home for config, auth, **sessions**, skills, plugins, and logs. See [docs.x.ai llms.txt](https://docs.x.ai/llms.txt) and [settings reference](https://docs.x.ai/build/settings/reference).
- Per-session files cited from [xai-org/grok-build user-guide 17-sessions](https://github.com/xai-org/grok-build/blob/main/crates/codegen/xai-grok-pager/docs/user-guide/17-sessions.md) and the txcript Grok format notes: a session directory with `summary.json` plus `updates.jsonl` (authoritative ACP stream) and/or `chat_history.jsonl`.
- This adapter discovers **those cited files only**. It does not invent other Grok filenames.
- Skills: official [Skills, Plugins & Marketplaces](https://docs.x.ai/build/features/skills-plugins-marketplaces) — `./.grok/skills/`, `~/.grok/skills/`, also `~/.agents/skills/`. Invoke `/skill-name`.

### Grok Bot / Grok-style local

- No separate public schema beyond the Cursor-style JSONL used on the agent-data layout above.
- If those roots are absent, do **not** fake a Grok adapter hit. Use `workspace-only`.

## Auto-detect

`snapshot_session.py --kind auto` sniffs rollout names, `.claude/projects`, `agent-transcripts`, `agent-data/agent-transcripts`, Cloud dump names, and Grok `summary.json` + `updates.jsonl` directories.
