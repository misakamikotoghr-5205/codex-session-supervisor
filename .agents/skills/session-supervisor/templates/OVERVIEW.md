# Supervisor overview

- run_id: REPLACE_RUN_ID
- created_at:
- updated_at:
- supervisor_session:
- main_session_id:
- main_session_kind: codex-rollout | cursor-cloud | cursor-local | grok-bot | claude-project | grok-build | workspace-only
- main_session_path_or_url:
- workspace:
- mode: auto | manual
- check_interval: 90s | 180s | 600s-fallback
- last_schedule: scheduled | stopped | fallback | unavailable

## Goal

- user_goal:
- success_criteria:
- non_goals:

## Status

- phase: identify | history | understand | fill | route | align | act | schedule | complete
- stuck_verdict: healthy | slow | stuck | blocked | complete
- last_fingerprint:
- last_snapshot:
- last_act: sent | queued | needs_host_tool | unavailable | skipped | recorded
- alignment: on-route | deviate
- understanding: [UNDERSTANDING.md](UNDERSTANDING.md)
- route: [ROUTE.md](ROUTE.md)
- ledger: [LEDGER.md](LEDGER.md)
- store: store.sqlite

## Stuck verdict

- status: healthy
- signals:
- since:
- overview_remedy_found:
- expansion_search_run:

## Nodes

| id | kind | status | slug | node md | original files | purpose of this node |
|---|---|---|---|---|---|---|
| N001 | goal | open | restated-goal | [nodes/N001-restated-goal.md](nodes/N001-restated-goal.md) | — | restates what done means |

## Papers

Master tagged list: [LEDGER.md](LEDGER.md). Do not dump the db here.

| title | url | purpose | serves_node | one-line use |
|---|---|---|---|---|
|  |  | diagnose \| algorithm \| eval \| harness \| recovery \| tooling \| architecture \| negative | N001 |  |

## Skills

Master tagged list: [LEDGER.md](LEDGER.md). Do not dump the db here.

| name | url | purpose | serves_node | one-line use |
|---|---|---|---|---|
|  |  | diagnose \| algorithm \| eval \| harness \| recovery \| tooling \| architecture \| negative | N001 |  |

## File index

See [FILE_INDEX.md](FILE_INDEX.md). That table marks original files without editing them.

## Blockers and remedies

| blocker | first_seen | overview_remedy | source_row | tried | outcome |
|---|---|---|---|---|---|
|  |  |  | paper:… / skill:… / node:… | no |  |

## Directives for the main session

- path: [DIRECTIVES.md](DIRECTIVES.md)
- last_updated:

## Search volume

- paper_floor: 500
- skill_floor: 500
- papers_in_db:
- skills_in_db:
- papers_remaining:
- skills_remaining:
- floor_met: false
- initial_queries:
- expansion_queries:
- papers_kept:
- skills_kept:
- log: [SEARCH_LOG.md](SEARCH_LOG.md)
- store: store.sqlite

## Next supervisor action

-
