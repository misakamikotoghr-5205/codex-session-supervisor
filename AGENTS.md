# AGENTS

This repository is a session-supervisor skill pack. The same skill watches another in-progress coding session from Codex, Cursor, Claude Code, or Grok.

When the user wants to supervise, watch, babysit, unstick, or shadow **another already-running conversation**, load `session-supervisor` from `.agents/skills/session-supervisor/SKILL.md`. Default mode is **auto** (self-wake). The supervisor may nudge and resume the other session; it must not become the implementer.

- Codex: `$session-supervisor`
- Cursor / Claude Code / Grok: `/session-supervisor`

Do not use that skill for ordinary single-session implementation.
