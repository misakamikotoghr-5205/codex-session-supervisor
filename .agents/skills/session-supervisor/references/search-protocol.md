# Search protocol

The supervisor is not allowed to judge nodes, stuckness, or remedies until a **large** search has been logged. Three to five queries is not enough.

## Why volume is required

A long-running coding task fails in specific ways: wrong algorithm, missing harness, bad recovery, weak eval, hidden skill. Those answers are scattered across papers, GitHub skills, and incident writeups. A small search overfits to the first blog post.

## Hard minimums

| Sweep | When | Distinct queries | Kept papers | Kept skills |
|---|---|---|---|---|
| Initial | First tick, before writing nodes | **24** | at least **6** | at least **6** |
| Expansion | Stuck, and overview has no matching remedy | **16** new | at least **3** new | at least **3** new |
| Refresh | Healthy tick, optional | 4 | 0 is ok | 0 is ok |

A **distinct query** changes the terms, corpus, or failure mode. Changing `site:` or the year counts. Re-running the same string does not.

If a corpus is unreachable, substitute another academic or skill corpus and log the substitution. Do not shrink the count.

## Query families (initial sweep)

Run all three families. Mix English and the user's language when the task is not English-only.

### Papers (8 queries)

Cover algorithm, evaluation, failure, and recovery. Use at least three of:

- arXiv (`site:arxiv.org`)
- Semantic Scholar
- Papers with Code
- ACL Anthology / OpenReview
- Google Scholar

Templates:

1. `<domain> <task-verb> survey 2023..2026`
2. `<algorithm or architecture> benchmark`
3. `<failure-mode> recovery OR retry OR rollback agent`
4. `long-running agent loop checkpoint progress.md`
5. `<library or stack> reproducibility pitfalls`
6. `tool-using LLM planning memory files`
7. `<eval-name or metric> limitations`
8. `multi-agent supervisor watchdog stuck worker`

Keep a paper only if you can write a purpose that a later stuck-tick could act on. "Looks relevant" is not a purpose.

### Skills (8 queries)

Cover Codex, Cursor, Claude Code, Grok, and generic `SKILL.md` repos. Use at least three of:

- GitHub code search for `SKILL.md`
- `github.com/topics/agent-skills` / `cursor-skills`
- agentskills.io / Tessl registry
- awesome-agent-skills lists

Templates:

1. `SKILL.md <domain>`
2. `SKILL.md long-running OR supervisor OR watchdog`
3. `site:github.com .agents/skills <stack>`
4. `codex OR claude OR grok skill <failure-mode>`
5. `cursor skill progress.md checkpoint`
6. `agent-loop-skill OR long-task-coordinator OR planning-with-files`
7. `<library> skill eval OR reproduce OR bisect`
8. `awesome agent skills <domain>`

Keep a skill only after you have opened its `SKILL.md` or README far enough to name a concrete use.

### Adjacent (8 queries)

These catch operational knowledge papers and skills miss:

1. Official docs for the main stack
2. Known GitHub issues matching the current error
3. Postmortems for the same class of stall
4. Recovery / rebase / flaky-test playbooks
5. Architecture notes for the repo's framework
6. Competing implementations
7. Evaluation harnesses
8. "What people do when this exact command hangs"

## Expansion sweep (stuck only)

Do this only after `OVERVIEW.md` has been read and no row's purpose matches the blocker.

Add 16 new queries that start from the **blocker text**, not from the original goal:

- 6 paper queries on the exact error / algorithm hole
- 6 skill queries on the exact missing workflow
- 4 adjacent queries on the exact command, file, or API

Append to `SEARCH_LOG.md`. Do not replace the initial sweep.

## Purpose tags (required)

Every kept paper and skill gets exactly one primary purpose:

| Purpose | Meaning |
|---|---|
| `diagnose` | Explains why this class of task stalls |
| `algorithm` | Gives a method the main task should use |
| `eval` | How to know the node is actually done |
| `harness` | Loop, checkpoint, or restart discipline |
| `recovery` | Rollback, retry, or isolate a failure |
| `tooling` | A skill or script to run as a chore |
| `architecture` | How to split nodes or files |
| `negative` | What not to do; keep it so we do not repeat it |

Optional secondary purpose is allowed. Purpose must be specific: `recovery: retry the flaky integration test after isolating network` beats `recovery`.

## Logging rules

Use [templates/SEARCH_LOG.md](../templates/SEARCH_LOG.md).

- Log queries that returned nothing. Zero-hit queries still count.
- Quote the exact query string.
- Keep 1–2 sentences per kept result, not an essay.
- Link the result to a node id once nodes exist (`N012`), or to `UNASSIGNED` until then.
- Never paste paywalled PDF text. Title, abstract-level summary, and URL are enough.

## Anti-patterns

- Stopping after the first promising paper
- Logging a GitHub repo as a skill without opening `SKILL.md`
- Marking 20 links as `algorithm` with no node mapping
- Searching only Chinese or only English for a bilingual task
- Treating this supervisor skill as the only skill you need
