# Node detection and file marking

A node is a **recoverable unit** of the main task. Nodes exist so a later stuck-tick can reopen one file and know what was tried.

## When to open a new node

Open a new `N###` when any of these change:

- Goal of the work (plan → implement → eval → fix)
- Primary file set
- Failure mode
- Decision that later ticks must not relitigate
- A verified success worth rolling back to

Do **not** open a new node for:

- Another attempt at the same error
- A log line
- A search you ran (those belong in `SEARCH_LOG.md`)
- Cosmetic edits

Stable ids: `N001`, `N002`, … never reuse, never renumber.

## Suggested node kinds

| Kind | Use |
|---|---|
| `goal` | User intent and success criteria |
| `setup` | Env, deps, data |
| `implement` | A feature slice |
| `verify` | Tests, eval, browser check |
| `decision` | A choice with alternatives |
| `failure` | A failed attempt with evidence |
| `recovery` | A rollback or retry |
| `chore` | Work the supervisor did for the main session |

## How to detect nodes from a read-only snapshot

Walk evidence in this order:

1. Explicit plan files (`progress.md`, `.agent/plans.md`, issue text)
2. Git commits and branch names
3. Transcript headings / "I will now" statements
4. Clusters of files changed together
5. Repeated errors (collapse into one `failure` node)

Name the slug after the work, not after the tool: `N004-auth-middleware`, not `N004-edited-five-files`.

## Mark original files without mutating them

"Mark" means **cite and index**, not edit.

For every original file on a node, write a row in `.supervisor/<run-id>/FILE_INDEX.md`:

```markdown
| path | node | role | purpose | evidence |
|---|---|---|---|---|
| src/auth.ts | N004 | implements | JWT verify for /me | commit abc123 |
| tests/auth.test.ts | N004 | tests | covers expired token | snapshot 12:04 |
```

Roles: `implements` | `reproduces` | `tests` | `configures` | `documents` | `blocked-by` | `generated`.

Also list the same files inside the node md.

Do **not** insert `// supervisor-node: N004` into source. That fights the main session. If a human later wants inline markers, they can ask.

## Node file

Create `.supervisor/<run-id>/nodes/N###-<slug>.md` from [templates/NODE.md](../templates/NODE.md).

Required sections:

- Status
- Kind
- What happened
- Original files (with purpose)
- Papers used (with purpose)
- Skills used (with purpose)
- Evidence
- Rollback point (git sha or "none")
- Remedy if this node is a failure

Update the same file on later ticks. Add a `## Tick <utc>` heading rather than rewriting history away.

## Linking

`OVERVIEW.md` has the table of nodes. Each node links back to the overview. `FILE_INDEX.md` is the reverse index (file → node). If those three disagree, the overview is wrong — fix it before chores.
