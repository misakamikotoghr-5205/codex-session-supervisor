"""Route report, on-route vs deviate, db-first change/rollback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .act import ActRequest, act
from .store import (
    connect,
    floor_status,
    list_claims,
    list_items,
    list_milestones,
    note_problem,
    search_support,
    upsert_md,
    upsert_milestone,
)


def proposed_milestones(claims: list[dict[str, Any]], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    papers = [i for i in items if i.get("kind") == "paper" and i.get("kept")]
    skills = [i for i in items if i.get("kind") == "skill" and i.get("kept")]
    goal = next((c for c in claims if c.get("kind") == "goal"), None)
    failed = next((c for c in claims if c.get("kind") == "failed"), None)
    rows = [
        {
            "id": "M001",
            "node_id": "N001",
            "title": "Restate goal and constraints",
            "status": "current",
            "why": (goal or {}).get("text") or "No goal claim yet",
            "cited": ",".join(x["url"] for x in (papers[:1] + skills[:1])),
        },
        {
            "id": "M002",
            "node_id": "N002",
            "title": "Stabilize the current failure",
            "status": "planned",
            "why": (failed or {}).get("text") or "No failure claim; keep verifying",
            "cited": ",".join(x["url"] for x in papers[1:3]),
        },
        {
            "id": "M003",
            "node_id": "N003",
            "title": "Verify and only then continue the feature",
            "status": "planned",
            "why": "Stay on-route. Supervisor does not implement the feature.",
            "cited": ",".join(x["url"] for x in skills[1:3]),
        },
    ]
    return rows


def render_route(run_id: str, status: dict[str, Any], milestones: list[dict[str, Any]]) -> str:
    lines = [
        "# Route",
        "",
        f"- run_id: {run_id}",
        f"- papers_in_db: {status['papers_in_db']}",
        f"- skills_in_db: {status['skills_in_db']}",
        f"- papers_remaining: {status['papers_remaining']}",
        f"- skills_remaining: {status['skills_remaining']}",
        f"- floor_met: {str(status['floor_met']).lower()}",
        f"- paper_floor: {status['paper_floor']}",
        f"- skill_floor: {status['skill_floor']}",
        f"- gaps: {status.get('gaps', 0)}",
        "",
        "Preliminary route from UNDERSTANDING.md plus cited rows in the local database.",
        "Do not invent papers or skills. Remaining counts are real.",
        "",
        "## Milestones",
        "",
        "| id | node | title | status | why | cited |",
        "|---|---|---|---|---|---|",
    ]
    for row in milestones:
        cited = (row.get("cited") or "").replace("|", " ")
        lines.append(
            f"| {row['id']} | {row.get('node_id') or '-'} | {row['title']} | "
            f"{row['status']} | {row['why']} | {cited or '-'} |"
        )
    lines += [
        "",
        "## Alignment",
        "",
        "- on-route: record the milestone only. Do not pause. Do not rewrite the feature.",
        "- deviate: pause at the next node. Discuss route change in the supervisor conversation.",
        "",
    ]
    return "\n".join(lines) + "\n"


def write_route(run_dir: Path, run_id: str = "") -> dict[str, Any]:
    dest = Path(run_dir)
    conn = connect(dest)
    try:
        status = floor_status(conn)
        claims = list_claims(conn)
        items = list_items(conn)
        milestones = list_milestones(conn) or proposed_milestones(claims, items)
        for row in milestones:
            upsert_milestone(
                conn,
                row["id"],
                row["title"],
                row["status"],
                node_id=row.get("node_id") or "",
                md_path=f"nodes/{row.get('node_id') or row['id']}.md",
                why=row.get("why") or "",
                cited=row.get("cited") or "",
            )
        upsert_md(conn, "ROUTE.md", "route", "index:route", "Proposed milestones cited from the local db")
        conn.commit()
        text = render_route(run_id or dest.name, status, milestones)
        path = dest / "ROUTE.md"
        path.write_text(text, encoding="utf-8")
        return {"path": str(path), "milestones": milestones, **status}
    finally:
        conn.close()


def classify_alignment(
    posture: str = "",
    current_node: str = "",
    route_nodes: list[str] | None = None,
    drifted: bool = False,
) -> str:
    explicit = (posture or "").strip().lower()
    if explicit in {"on-route", "on_route", "onroute"}:
        return "on-route"
    if explicit in {"deviate", "deviated", "off-route", "off_route"}:
        return "deviate"
    if drifted:
        return "deviate"
    planned = [n for n in (route_nodes or []) if n]
    if current_node and planned and current_node not in planned:
        return "deviate"
    return "on-route"


def pause_directive(next_node: str, reason: str) -> str:
    node = next_node or "the next node"
    return (
        "# Directives for the main session\n\n"
        "Read this when you next act. This is a pause from the supervisor, not a new spec.\n\n"
        "## Blocker\n\n"
        f"Deviated from ROUTE.md. Pause at {node}. {reason}\n\n"
        "## What you should do next\n\n"
        f"1. Stop at {node}. Do not continue the feature.\n"
        "2. Wait for the supervisor conversation to decide whether to change the route.\n\n"
        "## What you should not redo\n\n"
        "Do not rewrite the main feature. Do not skip ahead on the old route.\n"
    )


def align_session(
    run_dir: Path,
    posture: str = "",
    current_node: str = "",
    next_node: str = "",
    reason: str = "",
    kind: str = "workspace-only",
    session_id: str = "",
    status: str = "",
    act_fn=act,
) -> dict[str, Any]:
    dest = Path(run_dir)
    conn = connect(dest)
    try:
        milestones = list_milestones(conn)
        alignment = classify_alignment(
            posture=posture,
            current_node=current_node,
            route_nodes=[m.get("node_id") or "" for m in milestones],
        )
        next_id = next_node or current_node or (milestones[0]["node_id"] if milestones else "N001")
        if alignment == "on-route":
            mid = next((m["id"] for m in milestones if m.get("node_id") == next_id), "M001")
            upsert_milestone(
                conn,
                mid,
                next((m["title"] for m in milestones if m["id"] == mid), "Current milestone"),
                "current",
                node_id=next_id,
                md_path=f"nodes/{next_id}.md",
                why="on-route: recorded only",
            )
            conn.commit()
            result = act_fn(
                ActRequest(
                    kind=kind,
                    id=session_id,
                    status=status or "running",
                    message="on-route record only",
                    intent="record",
                )
            )
            return {
                "alignment": "on-route",
                "paused": False,
                "recorded": True,
                "next_node": next_id,
                "act": result.to_dict(),
            }
        text = pause_directive(next_id, reason or "Work left the proposed route.")
        (dest / "DIRECTIVES.md").write_text(text, encoding="utf-8")
        result = act_fn(
            ActRequest(
                kind=kind,
                id=session_id,
                status=status or "idle",
                message=text,
                intent="pause",
                verdict="blocked",
            )
        )
        conn.commit()
        return {
            "alignment": "deviate",
            "paused": True,
            "recorded": False,
            "next_node": next_id,
            "act": result.to_dict(),
            "directives": str(dest / "DIRECTIVES.md"),
        }
    finally:
        conn.close()


def _record_change(conn, dest: Path, problem: str, hits: list[dict[str, Any]], why: str) -> None:
    upsert_milestone(
        conn,
        "M-change",
        f"Change/rollback: {problem}",
        "planned",
        node_id="N-change",
        why=why,
        cited=",".join(h.get("url") or "" for h in hits[:5]),
    )
    conn.commit()
    write_route(dest)


def decide_change(
    run_dir: Path,
    problem: str,
    web_hits: list[dict[str, Any]] | None = None,
    do_fill: bool = False,
    fetchers=None,
    topic: str = "",
) -> dict[str, Any]:
    """Local database first. Web fill only if the db does not support the change."""
    dest = Path(run_dir)
    conn = connect(dest)
    try:
        quota = note_problem(conn, problem)
        hits = search_support(conn, problem)
        if hits:
            _record_change(conn, dest, problem, hits, "supported by local database")
            return {
                "source": "db",
                "supported": True,
                "web_needed": False,
                "hits": hits,
                "quota": quota,
                "executed": True,
            }
        if web_hits:
            from .store import seed_items

            seeded = [
                {
                    "kind": h.get("kind") or "paper",
                    "url": h["url"],
                    "title": h.get("title") or h["url"],
                    "summary": h.get("summary") or h.get("title") or "",
                    "purpose": h.get("purpose") or "recovery: web hit for route change",
                    "serves": h.get("serves") or "N-change",
                    "source_query": problem,
                    "corpus": h.get("corpus") or "web",
                }
                for h in web_hits
                if h.get("url")
            ]
            if seeded:
                seed_items(conn, seeded)
            _record_change(conn, dest, problem, web_hits, "supported after web rows were logged")
            return {
                "source": "web",
                "supported": True,
                "web_needed": False,
                "hits": web_hits,
                "quota": quota,
                "executed": True,
            }
        fill_status = None
        if do_fill:
            from .fill import fill_store

            conn.commit()
            fill_status = fill_store(
                dest,
                topic=topic or problem,
                problem=problem,
                query_budget=quota["queries"],
                min_new_papers=quota["papers"],
                min_new_skills=quota["skills"],
                fetchers=fetchers,
                sweep="expansion",
            )
            hits = search_support(conn, problem)
            if hits:
                _record_change(conn, dest, problem, hits, "supported after expanded web fill")
                return {
                    "source": "web",
                    "supported": True,
                    "web_needed": False,
                    "hits": hits,
                    "quota": quota,
                    "executed": True,
                    "fill": fill_status,
                }
        conn.commit()
        return {
            "source": "none",
            "supported": False,
            "web_needed": True,
            "hits": [],
            "quota": quota,
            "executed": False,
            "fill": fill_status,
        }
    finally:
        conn.close()
