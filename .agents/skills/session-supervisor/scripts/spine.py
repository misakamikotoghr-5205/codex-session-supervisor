#!/usr/bin/env python3
"""Supervisor spine: full history, understanding, 500/500 fill, route, align, ledger."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.fill import fill_store  # noqa: E402
from adapters.history import load_full_history  # noqa: E402
from adapters.ledger import write_ledger  # noqa: E402
from adapters.route import align_session, decide_change, write_route  # noqa: E402
from adapters.store import PAPER_FLOOR, SKILL_FLOOR, connect, floor_status, note_problem  # noqa: E402
from adapters.understand import write_understanding  # noqa: E402


def _print(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str))
    else:
        for key, value in payload.items():
            if key in {"claims", "milestones", "hits", "events"}:
                print(f"{key}: {len(value) if hasattr(value, '__len__') else value}")
            else:
                print(f"{key}: {value}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Supervisor spine (bystander).")
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    hist = sub.add_parser("history", help="Read the entire main-session history")
    hist.add_argument("--path", help="Transcript file or session folder")
    hist.add_argument("--workspace", default=".")
    hist.add_argument("--run-dir", required=True)

    sub.add_parser("status", help="Floor counts in the local db").add_argument("--run-dir", required=True)

    fill = sub.add_parser("fill", help="Batch-fill papers/skills toward the 500+500 floor")
    fill.add_argument("--run-dir", required=True)
    fill.add_argument("--topic", default="")
    fill.add_argument("--paper-floor", type=int, default=PAPER_FLOOR)
    fill.add_argument("--skill-floor", type=int, default=SKILL_FLOOR)
    fill.add_argument("--query-budget", type=int, default=0, help="Minimum distinct queries this sweep")
    fill.add_argument("--problem", default="", help="Recurring problem; raises the query budget")

    sub.add_parser("route", help="Write ROUTE.md from the db").add_argument("--run-dir", required=True)

    align = sub.add_parser("align", help="On-route record or deviate+pause")
    align.add_argument("--run-dir", required=True)
    align.add_argument("--posture", default="", help="on-route | deviate")
    align.add_argument("--current-node", default="")
    align.add_argument("--next-node", default="")
    align.add_argument("--reason", default="")
    align.add_argument("--kind", default="workspace-only")
    align.add_argument("--id", dest="session_id", default="")
    align.add_argument("--status", default="")

    change = sub.add_parser("change", help="Db-first change/rollback")
    change.add_argument("--run-dir", required=True)
    change.add_argument("--problem", required=True)
    change.add_argument(
        "--no-fill",
        action="store_true",
        help="Do not expand into web corpora when the local db has no support",
    )

    sub.add_parser("ledger", help="Write LEDGER.md and split node mds").add_argument("--run-dir", required=True)

    args = parser.parse_args()
    run_dir = Path(getattr(args, "run_dir"))
    run_dir.mkdir(parents=True, exist_ok=True)

    if args.cmd == "history":
        path = Path(args.path) if args.path else None
        history = load_full_history(path, workspace=Path(args.workspace))
        payload = write_understanding(run_dir, history, run_id=run_dir.name)
        payload = {
            "path": payload["path"],
            "events_read": payload["events_read"],
            "claims": len(payload["claims"]),
            "complete": history.get("complete"),
            "chunked": history.get("chunked"),
        }
        _print(payload, args.json)
        return 0
    if args.cmd == "status":
        conn = connect(run_dir)
        try:
            _print(floor_status(conn), args.json)
        finally:
            conn.close()
        return 0
    if args.cmd == "fill":
        query_budget = args.query_budget
        extra_papers = 0
        extra_skills = 0
        if args.problem:
            conn = connect(run_dir)
            try:
                quota = note_problem(conn, args.problem)
                conn.commit()
            finally:
                conn.close()
            query_budget = max(query_budget, quota["queries"])
            extra_papers = quota["papers"]
            extra_skills = quota["skills"]
        payload = fill_store(
            run_dir,
            topic=args.topic or args.problem,
            problem=args.problem,
            paper_floor=args.paper_floor,
            skill_floor=args.skill_floor,
            query_budget=query_budget,
            min_new_papers=extra_papers,
            min_new_skills=extra_skills,
            sweep="expansion" if query_budget else "initial",
        )
        _print(payload, args.json)
        return 0 if payload.get("floor_met") or payload.get("gaps") or payload.get("queries_this_fill") else 1
    if args.cmd == "route":
        _print(write_route(run_dir, run_id=run_dir.name), args.json)
        return 0
    if args.cmd == "align":
        _print(
            align_session(
                run_dir,
                posture=args.posture,
                current_node=args.current_node,
                next_node=args.next_node,
                reason=args.reason,
                kind=args.kind,
                session_id=args.session_id,
                status=args.status,
            ),
            args.json,
        )
        return 0
    if args.cmd == "change":
        _print(
            decide_change(run_dir, args.problem, do_fill=not args.no_fill),
            args.json,
        )
        return 0
    if args.cmd == "ledger":
        _print(write_ledger(run_dir, run_id=run_dir.name), args.json)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
