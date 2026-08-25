# Supervisor spine

The supervisor is an **objective bystander**. It reads, records, decides the route, and may pause/nudge/resume. It does not implement the main feature.

```text
IDENTIFY -> HISTORY -> UNDERSTAND -> FILL -> ROUTE -> ALIGN -> CHANGE? -> ACT -> LEDGER -> PERSIST -> SCHEDULE
```

## 1. Full history

Load the entire main-session folder / transcript / rollouts / existing md. Not a tail snapshot. Chunk if huge; the first understanding must still cover every chunk.

```text
scripts/spine.py history --path <transcript-or-dir> --workspace <worker-root> --run-dir .supervisor/<run-id>
```

## 2. UNDERSTANDING.md

Objective tagged claims: goal, constraints, tried, worked, failed, current node, risks. No cheerleading.

## 3. Fill 500 + 500

See [search-protocol.md](search-protocol.md). Batch into `store.sqlite`. Auto ticks may continue the fill. `ROUTE.md` reports in-db vs remaining.

## 4. ROUTE.md

Proposed milestones, why, cited papers/skills from the db.

## 5. Align

- **On-route:** record the milestone in the db. Do not pause. Do not rewrite the feature.
- **Deviate:** pause at the **next node**. Write `DIRECTIVES.md` and ACT with `--intent pause`. Discuss the route in the supervisor conversation.

```text
scripts/spine.py align --run-dir .supervisor/<run-id> --posture on-route|deviate --next-node N002
```

## 6. Change / rollback

Local db first, then an expanded web fill. Recurring problems increase the search quota (`32 × 2^(n-1)`). Fill resumes page offsets across auto ticks.

```text
scripts/spine.py change --run-dir .supervisor/<run-id> --problem "rollback the parser node"
```

## 7. Master vs split

- **Master** `LEDGER.md` (overview points here): statistics — every md, milestone, paper, skill, each with its **own tag and short explanation**. Index, not essay.
- **Split** `nodes/<id>.md`: progress, what moved, **pros and cons**.

```text
scripts/spine.py ledger --run-dir .supervisor/<run-id>
```

Auto mode still self-wakes after each tick. The 500/500 fill is the first-phase job.
