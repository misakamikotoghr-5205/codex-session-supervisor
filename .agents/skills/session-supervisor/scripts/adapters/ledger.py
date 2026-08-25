"""Master ledger (statistics + tags) and split milestone mds."""

from __future__ import annotations

from pathlib import Path

from .store import connect, list_items, list_mds, list_milestones, upsert_md


def render_ledger(run_id: str, mds, milestones, papers, skills) -> str:
    lines = [
        "# Ledger",
        "",
        f"- run_id: {run_id}",
        f"- md_count: {len(mds)}",
        f"- milestone_count: {len(milestones)}",
        f"- paper_count: {len(papers)}",
        f"- skill_count: {len(skills)}",
        "",
        "Master index. Statistics over the database. Each row has its own tag and a short explanation.",
        "Essays live in the split mds, not here.",
        "",
        "## MDs",
        "",
        "| path | kind | tag | explanation |",
        "|---|---|---|---|",
    ]
    for row in mds:
        lines.append(
            f"| {row['path']} | {row['kind']} | {row['tag']} | {row.get('explanation') or '-'} |"
        )
    if not mds:
        lines.append("| — | — | — | — |")
    lines += [
        "",
        "## Milestones",
        "",
        "| id | node | title | status | tag | explanation |",
        "|---|---|---|---|---|---|",
    ]
    for row in milestones:
        lines.append(
            f"| {row['id']} | {row.get('node_id') or '-'} | {row['title']} | "
            f"{row['status']} | milestone:{row['status']} | {row.get('why') or '-'} |"
        )
    if not milestones:
        lines.append("| — | — | — | — | — | — |")
    lines += [
        "",
        "## Papers",
        "",
        "| title | url | tag | explanation | serves |",
        "|---|---|---|---|---|",
    ]
    for row in papers:
        lines.append(
            f"| {row.get('title') or '-'} | {row.get('url')} | {row.get('purpose') or '-'} | "
            f"{row.get('summary') or '-'} | {row.get('serves') or '-'} |"
        )
    if not papers:
        lines.append("| — | — | — | — | — |")
    lines += [
        "",
        "## Skills",
        "",
        "| title | url | tag | explanation | serves |",
        "|---|---|---|---|---|",
    ]
    for row in skills:
        lines.append(
            f"| {row.get('title') or '-'} | {row.get('url')} | {row.get('purpose') or '-'} | "
            f"{row.get('summary') or '-'} | {row.get('serves') or '-'} |"
        )
    if not skills:
        lines.append("| — | — | — | — | — |")
    lines.append("")
    return "\n".join(lines) + "\n"


def render_split_md(milestone: dict, progress: str = "", moved: str = "", pros: str = "", cons: str = "") -> str:
    node = milestone.get("node_id") or milestone.get("id") or "N000"
    title = milestone.get("title") or node
    return (
        f"# {node} — {title}\n\n"
        f"- id: {node}\n"
        f"- milestone: {milestone.get('id') or '-'}\n"
        f"- status: {milestone.get('status') or 'open'}\n"
        f"- tag: split:{milestone.get('status') or 'open'}\n\n"
        "## Progress\n\n"
        f"{progress or milestone.get('why') or 'No progress recorded yet.'}\n\n"
        "## What moved\n\n"
        f"{moved or '-'}\n\n"
        "## Pros\n\n"
        f"{pros or '-'}\n\n"
        "## Cons\n\n"
        f"{cons or '-'}\n"
    )


def write_ledger(run_dir: Path, run_id: str = "") -> dict[str, str]:
    dest = Path(run_dir)
    nodes = dest / "nodes"
    nodes.mkdir(parents=True, exist_ok=True)
    conn = connect(dest)
    try:
        mds = list_mds(conn)
        milestones = list_milestones(conn)
        papers = [i for i in list_items(conn, "paper") if i.get("kept")]
        skills = [i for i in list_items(conn, "skill") if i.get("kept")]
        for row in milestones:
            node = row.get("node_id") or row["id"]
            path = nodes / f"{node}.md"
            if not path.is_file():
                path.write_text(render_split_md(row), encoding="utf-8")
            upsert_md(
                conn,
                f"nodes/{path.name}",
                "node",
                f"split:{row.get('status') or 'open'}",
                row.get("why") or row.get("title") or node,
            )
        upsert_md(conn, "LEDGER.md", "ledger", "index:master", "Tagged statistics over the local database")
        conn.commit()
        mds = list_mds(conn)
        text = render_ledger(run_id or dest.name, mds, milestones, papers, skills)
        ledger = dest / "LEDGER.md"
        ledger.write_text(text, encoding="utf-8")
        return {"ledger": str(ledger), "nodes": str(nodes)}
    finally:
        conn.close()
