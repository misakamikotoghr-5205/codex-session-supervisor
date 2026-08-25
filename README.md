# Codex Session Supervisor

[English](README.md) | [中文](README.zh.md)

A **Codex skill** for a **new conversation** that supervises **another in-progress task**.

It does not implement the main feature. It:

1. Runs a **high-volume** web search for papers and `SKILL.md` skills
2. Reads the other session **read-only**
3. Detects recoverable **nodes**, marks original files by citation, and writes one md per node
4. Maintains an **overview md** that indexes every node, paper, and skill — each with a **purpose**
5. Detects whether the main task is **stuck**
6. If stuck, reads the overview for a remedy first; only then expands the search
7. Helps the main conversation with **chores** (repro, isolate, directives, side-branch patch)

This exists because Cursor/Codex do not ship a first-party “watch the other live session, log nodes, recover from markdown” skill.

## Install

### This repo (Codex discovers it automatically)

The skill lives at:

```text
.agents/skills/session-supervisor/
```

Open the project in Codex and invoke `$session-supervisor`, or let Codex pick it when you ask to supervise another session.

### Global (any repo)

```bash
mkdir -p ~/.agents/skills ~/.codex/skills
cp -R .agents/skills/session-supervisor ~/.agents/skills/session-supervisor
cp -R .agents/skills/session-supervisor ~/.codex/skills/session-supervisor
```

Restart Codex after copying.

### Cursor

Copy the same folder to `.cursor/skills/session-supervisor` or `~/.cursor/skills/session-supervisor`. The loop also uses Cursor Cloud MCP (`list-cloud-agents`, `batch-fetch-details`) when those tools exist.

## Use

Open a **new** Codex or Cursor conversation in the same workspace as the main task:

```text
Use $session-supervisor to watch the other in-progress session.
Main session: <rollout path | session uuid | Cursor agent URL | "latest other session in this repo">
Goal: <one sentence>
Check every 10 minutes.
```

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

## Rules the skill enforces

- **24 distinct queries** on the first tick (8 papers, 8 skills, 8 adjacent). A handful of searches is a failed tick.
- Every kept paper and skill has a purpose: `diagnose`, `algorithm`, `eval`, `harness`, `recovery`, `tooling`, `architecture`, or `negative`.
- Main-session rollouts and transcripts are **read-only**.
- Original source files are **cited in FILE_INDEX.md**, not annotated in place.
- Stuck recovery order: **overview → expand search → chore**.
- Chores go on a side branch or into `DIRECTIVES.md`. The supervisor does not take over the feature.

## Layout

```text
.agents/skills/session-supervisor/
  SKILL.md
  agents/openai.yaml
  references/
    search-protocol.md
    read-only-contract.md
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
```

## License

MIT
