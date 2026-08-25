# Search protocol

The first understanding must exist before the fill. The fill is a **hard floor**, not a metaphor: **500 papers and 500 skills** in the local database, each tagged. Do not invent rows.

## Local database

All queries and kept/rejected rows go in `.supervisor/<run-id>/store.sqlite`.

```text
scripts/spine.py fill --run-dir .supervisor/<run-id> --topic "<goal from UNDERSTANDING.md>"
scripts/spine.py status --run-dir .supervisor/<run-id>
```

Each item row: title, url, corpus, one-line summary, **purpose tag**, which understanding-claim or route-node it serves, kept/rejected, source query.

Dedup by `(kind, url)`. Log every query. Failed fetches are **gaps**, not padded hits.

## Hard floors

| Sweep | When | Distinct queries | Kept papers | Kept skills |
|---|---|---|---|---|
| Fill | After UNDERSTANDING.md, first phase (may span auto ticks) | as many as needed to page corpora | **500** | **500** |
| Change/rollback | Route change proposed | **db first**, then web | — | — |
| Recurring problem | Same blocker seen again | `32 × 2^(n-1)` new queries | `max(8, queries/4)` new | same |

A **distinct query** changes the terms, corpus, or page offset. Re-running the same string at the same offset does not count as new.

If a corpus is unreachable, log the gap and try another cited corpus (arXiv, OpenAlex, Semantic Scholar, GitHub `SKILL.md`). Do not shrink the floor. `ROUTE.md` must show `papers_in_db` / `skills_in_db` / remaining.

## Cited corpora (batch / paginate)

Papers:

- arXiv API: `http://export.arxiv.org/api/query` (`start`, `max_results`)
- OpenAlex: `https://api.openalex.org/works`
- Semantic Scholar graph search when a key exists

Skills:

- GitHub code search: `filename:SKILL.md` (needs `GITHUB_TOKEN` / `GH_TOKEN` or the request is a logged gap)
- agentskills.io / awesome-agent-skills lists when reachable

Do not invent a paper or skill to hit 500. A first complete batch that reaches the floor can write the preliminary route. Until then the route report still writes remaining counts.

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

## Change / rollback search order

1. Query the **local database** (`scripts/spine.py change --problem "…"`).
2. If a kept row supports the change, update `ROUTE.md` and send the directive.
3. If the db does not support it, search the web and log new rows.
4. If the **same problem repeats**, raise the quota. Never stay at the old 16-query expansion.

## Anti-patterns

- Tail-only reading instead of full history
- Padding fake rows to look like 500
- Skipping the db and going straight to the web for a route change
- Dumping every paper into `OVERVIEW.md` (that is `LEDGER.md` + the db)
- Treating 24 queries as the first-tick floor (replaced)
