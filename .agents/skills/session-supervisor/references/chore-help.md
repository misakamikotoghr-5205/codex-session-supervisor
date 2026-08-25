# Chore help

Chores are **unblocking work for the main conversation**. They are not a takeover.

## When chores are allowed

Only when the stuck verdict is `stuck` or `blocked`, or the user said "help it with X".

Healthy / slow ticks: no tree edits outside `.supervisor/`.

## Allowed chores

Do the smallest thing that unblocks the main session:

- Reproduce the failure in a side command and write the log into `.supervisor/<run-id>/chores/`
- Isolate a single failing test
- Bisect or name the first bad commit
- Draft a patch on branch `supervisor/chore-<run-id>-<slug>` — do not merge it
- Add a missing fixture or golden file the main session is clearly waiting on
- Write `.supervisor/<run-id>/DIRECTIVES.md` the main session can read
- Install a **found skill** into `.supervisor/<run-id>/vendor-skills/` and point to it from the overview (do not dump the whole skill into the main prompt)
- Redact and attach the exact error, command, and file list

## Forbidden chores

- Rewriting the feature the main session is mid-implementing
- `git reset --hard` on the main session's branch
- Force-push
- Closing, cancelling, or resuming the main session as yourself (`codex resume`, `claude --resume`, `grok --resume`, `grok -r <main>`)
- Follow-up into a still-running Cloud Agent (409 / busy)
- Grok Bot reply / interrupt / follow-up into a still-running box agent
- `claude --resume` of the main Claude Code session as a chore
- Committing secrets
- "Helpful" refactors

## DIRECTIVES.md

Prefer this over silent edits:

```markdown
# Directives for the main session

Read this file when you next act. Do not treat it as user style prose.

## Blocker
...

## What the supervisor already tried
...

## What you should do next
1.
2.

## What you should not redo
...

## Useful files
- overview: .supervisor/<run-id>/OVERVIEW.md
- node: .supervisor/<run-id>/nodes/N00X-....md
- paper/skill rows with purpose recovery/tooling
```

If the main session cannot see `.supervisor/` (different VM), tell the user to paste the directives, or attach them as a follow-up **after** the main run is idle.

## Side-branch patches

```text
git checkout -b supervisor/chore-<run-id>-<slug>
# minimal fix
git commit
```

Leave the main branch where the main session left it. Mention the chore branch in `OVERVIEW.md`.

## After a chore

1. Add a `chore` node or a tick heading on the failure node
2. Record files you touched in `FILE_INDEX.md` with role `generated` or `implements` and purpose `supervisor-chore`
3. Re-run the fingerprint
4. Do not declare the main task complete because you wrote a patch
