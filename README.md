# Session Supervisor

[English](README.md) | [中文](README.zh.md)

A **session-supervisor skill** for a **new conversation** that supervises **another in-progress task**.

It is host-agnostic. The same skill body works from Codex, Cursor, Claude Code, and Grok. Thin adapters discover transcripts; they do not change the supervisor loop.

It does not implement the main feature. It:

1. Runs a **high-volume** web search for papers and `SKILL.md` skills
2. Reads the other session **read-only**
3. Detects recoverable **nodes**, marks original files by citation, and writes one md per node
4. Maintains an **overview md** that indexes every node, paper, and skill — each with a **purpose**
5. Detects whether the main task is **stuck**
6. If stuck, reads the overview for a remedy first; only then expands the search
7. Helps the main conversation with **chores** (repro, isolate, directives, side-branch patch)

This exists because the hosts do not ship a first-party “watch the other live session, log nodes, recover from markdown” skill.

## Install

Canonical skill body (do not fork it):

```text
.agents/skills/session-supervisor/
```

`./install.sh` links or copies that folder into the host skill paths. Prefer links so the copies cannot drift.

```bash
./install.sh              # project links + user-level copies
./install.sh --project    # this repo only
./install.sh --user       # your home dirs only
./install.sh --mode copy  # if symlinks are unavailable
```

| Host | Project path | User path | Invoke |
|---|---|---|---|
| Codex | `.agents/skills/session-supervisor/` | `~/.agents/skills/` and `~/.codex/skills/` | `$session-supervisor` |
| Cursor | `.cursor/skills/session-supervisor/` (also loads `.agents/skills/`) | `~/.cursor/skills/` | `/session-supervisor` |
| Claude Code | `.claude/skills/session-supervisor/` | `~/.claude/skills/` | `/session-supervisor` |
| Grok Build | `.grok/skills/session-supervisor/` (also loads `~/.agents/skills/`) | `~/.grok/skills/` | `/session-supervisor` |

Restart the host after a user-level install. In this repo, project links are committed so Cursor / Claude Code / Grok can load the skill without an extra step on Unix.

## Use

Open a **new** conversation in the same workspace as the main task:

```text
Use session-supervisor to watch the other in-progress session.
Main session: <transcript path | session id | Cursor agent URL | "latest other session in this repo">
Goal: <one sentence>
Check every 10 minutes.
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
  nodes/N00X-*.md
  snapshots/<utc>.md
  chores/
```

`TARGET.md` kinds that are actually implemented:

`codex-rollout` | `cursor-cloud` | `cursor-local` | `claude-code` | `grok-build` | `grok-agent` | `workspace-only`

If no transcript is reachable, set `kind: workspace-only` and supervise from git / tests / progress files. Do not invent a session format.

## Session discovery

`scripts/list_sessions.py` and `scripts/snapshot_session.py` use thin adapters. Layouts and citations: [`.agents/skills/session-supervisor/references/session-adapters.md`](.agents/skills/session-supervisor/references/session-adapters.md).

| kind | Reads |
|---|---|
| `codex-rollout` | `~/.codex/sessions/**/rollout-*.jsonl` |
| `claude-code` | `~/.claude/projects/**/*.jsonl` |
| `cursor-local` | `~/.cursor/projects/*/agent-transcripts/` |
| `cursor-cloud` | MCP list/fetch, then dumps under `/tmp/cursor/cloud-agent-transcripts/` |
| `grok-build` | `~/.grok/sessions/**/summary.json` + `updates.jsonl` / `chat_history.jsonl` |
| `grok-agent` | `/home/box/agent-data/agent-transcripts/<agentId>/*.jsonl` and other configured roots |
| `workspace-only` | git and working-tree evidence |

Cursor Cloud: never send a follow-up into a still-running agent. Observe only.

Prove non-Codex listing locally:

```bash
python3 .agents/skills/session-supervisor/scripts/tests/test_adapters.py
python3 .agents/skills/session-supervisor/scripts/tests/run_dry_run.py
```

## Rules the skill enforces

- **24 distinct queries** on the first tick (8 papers, 8 skills, 8 adjacent). A handful of searches is a failed tick.
- Every kept paper and skill has a purpose: `diagnose`, `algorithm`, `eval`, `harness`, `recovery`, `tooling`, `architecture`, or `negative`.
- Main-session rollouts and transcripts are **read-only**.
- Original source files are **cited in FILE_INDEX.md**, not annotated in place.
- Stuck recovery order: **overview → expand search → chore**.
- Chores go on a side branch or into `DIRECTIVES.md`. The supervisor does not take over the feature.

## Layout

```text
.agents/skills/session-supervisor/   # canonical body
.cursor/skills/session-supervisor/   # link/copy
.claude/skills/session-supervisor/   # link/copy
.grok/skills/session-supervisor/     # link/copy
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md
    read-only-contract.md
    session-adapters.md
    node-detection.md
    stuck-detection.md
    chore-help.md
  templates/
  scripts/
    init_run.sh
    list_sessions.py
    snapshot_session.py
    fingerprint_progress.py
    validate_overview.py
    adapters/
    tests/
```

## License

MIT
