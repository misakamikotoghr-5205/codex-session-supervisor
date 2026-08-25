# Stuck detection

Stuck is a **verdict with evidence**, not a vibe.

## Signals

| Signal | Strength | How to see it |
|---|---|---|
| Fingerprint unchanged across two ticks | hard | `scripts/fingerprint_progress.py` |
| Same error hash 3+ times | hard | snapshot errors |
| Same command loop (cwd + argv) 3+ times | hard | transcript tool calls |
| Waiting on secret / missing auth / 409 busy | hard | events / tool output |
| Transcript grows, git/tests do not | strong | compare snapshot sizes vs `git status` |
| Worker only says "still working" | strong | last assistant text |
| No new file mtime in the claimed workset | strong | `FILE_INDEX.md` paths |
| Long test/build with changing logs | weak (maybe healthy) | log tail |
| User queued a follow-up | weak (pause chores) | message queue |

**Stuck** if 1 hard signal or 2 strong signals.

**Slow** if only weak signals, or a long job with changing artifacts.

**Blocked** if the next action is owned by a human (secret, product choice).

**Healthy** if fingerprint moved and errors are new rather than repeated.

**Complete** if the main session's success criteria in `OVERVIEW.md` are met with evidence.

## Fingerprint

`scripts/fingerprint_progress.py` hashes:

- `git rev-parse HEAD`
- `git status --porcelain`
- `git diff --stat`
- mtimes of files in `FILE_INDEX.md` (if present, `--file-index`)
- last snapshot error list (`--snapshot`, the `## Errors` section)
- transcript size + mtime (`--transcript`) so a thinking-only session that only grows the JSONL does not look hard-stuck
- last 20 lines of the main progress file, if any (`--progress`)
- when the workspace is **not a git repo**, mtimes of recent working-tree files so persist/fingerprint still move

Store the hex in `OVERVIEW.md` and in the snapshot. Unchanged hex + no new errors = hard stuck on the next tick, unless a long job is explicitly in progress **and** its log file grew.

## What is not stuck

- First tick (no previous fingerprint)
- Waiting for CI when checks are still pending and the SHA is new
- A test run whose log is still appending
- The supervisor itself thinking

## Record the verdict

In `OVERVIEW.md`:

```markdown
## Stuck verdict

- status: stuck
- signals: fingerprint-unchanged, repeated-error:ECONNRESET
- since: 2026-08-25T01:10:00Z
- overview_remedy_found: no
- expansion_search_run: yes
```

Then follow the recover rule in `SKILL.md`: overview first, expand search second, chore third.
