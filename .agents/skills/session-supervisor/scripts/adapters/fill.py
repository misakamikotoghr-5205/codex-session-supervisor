"""Fill the local store toward the 500 paper + 500 skill floor.

Do not invent rows. Failed fetches are gaps. Batching is required.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .common import collapse
from .store import (
    PAPER_FLOOR,
    SKILL_FLOOR,
    connect,
    floor_status,
    get_cursor,
    list_items,
    list_queries,
    log_query,
    set_cursor,
    upsert_item,
)

Fetcher = Callable[[str, int, int], dict[str, Any]]
# returns {hits: [item dicts], total: int|None, gap: str}


def _http_get(url: str, headers: dict[str, str] | None = None, timeout: float = 20) -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "session-supervisor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace") if exc.fp else str(exc)
        return int(exc.code), detail
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, str(exc)


def fetch_arxiv(query: str, offset: int, limit: int) -> dict[str, Any]:
    qs = urllib.parse.urlencode(
        {
            "search_query": f"all:{query}",
            "start": offset,
            "max_results": min(limit, 100),
        }
    )
    code, body = _http_get(f"http://export.arxiv.org/api/query?{qs}")
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"arxiv HTTP {code}: {collapse(body, 160)}"}
    hits: list[dict[str, Any]] = []
    for block in body.split("<entry>")[1:]:
        title = _xml_text(block, "title")
        link = ""
        for line in block.split("<id>")[1:]:
            link = line.split("</id>", 1)[0].strip()
            break
        if not link:
            continue
        hits.append(
            {
                "kind": "paper",
                "url": link,
                "title": " ".join(title.split()),
                "corpus": "arxiv",
                "summary": collapse(_xml_text(block, "summary"), 240),
                "purpose": "diagnose: related paper from arXiv batch",
                "external_id": link.rsplit("/", 1)[-1],
            }
        )
    return {"hits": hits, "total": None, "gap": ""}


def fetch_openalex(query: str, offset: int, limit: int) -> dict[str, Any]:
    page = (offset // max(limit, 1)) + 1
    qs = urllib.parse.urlencode(
        {"search": query, "per-page": min(limit, 50), "page": page}
    )
    code, body = _http_get(f"https://api.openalex.org/works?{qs}")
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"openalex HTTP {code}: {collapse(body, 160)}"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"hits": [], "total": 0, "gap": "openalex: invalid json"}
    hits = []
    for work in payload.get("results") or []:
        loc = work.get("primary_location") if isinstance(work.get("primary_location"), dict) else {}
        url = (loc or {}).get("landing_page_url") or work.get("id") or ""
        doi = work.get("doi") or ""
        if not url and doi:
            doi = str(doi)
            url = doi if doi.startswith("http") else f"https://doi.org/{doi.removeprefix('https://doi.org/')}"
        if not url:
            continue
        hits.append(
            {
                "kind": "paper",
                "url": str(url),
                "title": work.get("display_name") or work.get("title") or url,
                "corpus": "openalex",
                "summary": collapse(str(work.get("display_name") or ""), 240),
                "purpose": "algorithm: related work from OpenAlex batch",
                "external_id": work.get("id") or "",
            }
        )
    return {"hits": hits, "total": payload.get("meta", {}).get("count"), "gap": ""}


def fetch_github_skills(query: str, offset: int, limit: int) -> dict[str, Any]:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
    headers = {"User-Agent": "session-supervisor/1.0", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    page = (offset // max(limit, 1)) + 1
    qs = urllib.parse.urlencode(
        {"q": f"{query} filename:SKILL.md", "per_page": min(limit, 30), "page": page}
    )
    code, body = _http_get(f"https://api.github.com/search/code?{qs}", headers=headers)
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"github HTTP {code}: {collapse(body, 160)}"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"hits": [], "total": 0, "gap": "github: invalid json"}
    hits = []
    for item in payload.get("items") or []:
        html = item.get("html_url") or ""
        if not html:
            continue
        repo = (item.get("repository") or {}).get("full_name") or ""
        hits.append(
            {
                "kind": "skill",
                "url": html,
                "title": item.get("name") or "SKILL.md",
                "corpus": "github",
                "summary": collapse(f"SKILL.md in {repo}", 240),
                "purpose": "tooling: GitHub SKILL.md from batch search",
                "external_id": item.get("sha") or html,
            }
        )
    return {"hits": hits, "total": payload.get("total_count"), "gap": ""}


def fetch_semantic_scholar(query: str, offset: int, limit: int) -> dict[str, Any]:
    headers = {"User-Agent": "session-supervisor/1.0"}
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY") or os.environ.get("S2_API_KEY") or ""
    if key:
        headers["x-api-key"] = key
    qs = urllib.parse.urlencode(
        {
            "query": query,
            "offset": offset,
            "limit": min(limit, 100),
            "fields": "title,url,abstract,externalIds,paperId",
        }
    )
    code, body = _http_get(
        f"https://api.semanticscholar.org/graph/v1/paper/search?{qs}", headers=headers
    )
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"s2 HTTP {code}: {collapse(body, 160)}"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"hits": [], "total": 0, "gap": "s2: invalid json"}
    return {
        "hits": parse_semantic_scholar(payload),
        "total": payload.get("total"),
        "gap": "",
    }


def parse_semantic_scholar(payload: dict[str, Any]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for paper in payload.get("data") or []:
        paper_id = paper.get("paperId") or ""
        url = paper.get("url") or (f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else "")
        if not url:
            continue
        hits.append(
            {
                "kind": "paper",
                "url": str(url),
                "title": paper.get("title") or url,
                "corpus": "s2",
                "summary": collapse(str(paper.get("abstract") or paper.get("title") or ""), 240),
                "purpose": "algorithm: related work from Semantic Scholar batch",
                "external_id": paper_id,
            }
        )
    return hits


def fetch_skills_sh(query: str, offset: int, limit: int) -> dict[str, Any]:
    page = (offset // max(limit, 1)) + 1
    qs = urllib.parse.urlencode(
        {"query": query, "page": page, "pageSize": min(limit, 100)}
    )
    code, body = _http_get(f"https://skills.sh/api/skills?{qs}")
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"skills-sh HTTP {code}: {collapse(body, 160)}"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"hits": [], "total": 0, "gap": "skills-sh: invalid json"}
    hits = parse_skill_index(payload, corpus="skills-sh")
    total = payload.get("total") or payload.get("count") or payload.get("total_count")
    return {"hits": hits, "total": total, "gap": ""}


def fetch_claudskills(query: str, offset: int, limit: int) -> dict[str, Any]:
    qs = urllib.parse.urlencode(
        {"q": query, "limit": min(limit, 200), "offset": offset}
    )
    code, body = _http_get(f"https://claudskills.com/api/v1/skills?{qs}")
    if code != 200:
        return {"hits": [], "total": 0, "gap": f"claudskills HTTP {code}: {collapse(body, 160)}"}
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return {"hits": [], "total": 0, "gap": "claudskills: invalid json"}
    hits = parse_skill_index(payload, corpus="claudskills")
    return {"hits": hits, "total": payload.get("total"), "gap": ""}


def parse_skill_index(payload: Any, corpus: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("items") or payload.get("skills") or payload.get("data") or []
    else:
        items = []
    hits: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = (
            item.get("url")
            or item.get("html_url")
            or item.get("githubUrl")
            or item.get("github_url")
            or ""
        )
        source = item.get("source") or item.get("repo") or ""
        skill_id = item.get("skillId") or item.get("slug") or item.get("id") or ""
        if not url and corpus == "skills-sh" and source and skill_id:
            url = f"https://skills.sh/{source}/{skill_id}"
        if not url:
            continue
        title = item.get("name") or item.get("title") or item.get("skillId") or "SKILL.md"
        hits.append(
            {
                "kind": "skill",
                "url": str(url),
                "title": str(title),
                "corpus": corpus,
                "summary": collapse(str(item.get("description") or title), 240),
                "purpose": "tooling: skill index row from batch search",
                "external_id": str(skill_id or url),
            }
        )
    return hits


def _xml_text(block: str, tag: str) -> str:
    open_tag = f"<{tag}"
    start = block.find(open_tag)
    if start < 0:
        return ""
    start = block.find(">", start) + 1
    end = block.find(f"</{tag}>", start)
    if end < 0:
        return ""
    return block[start:end].strip()


PAPER_CORPORA = ("arxiv", "openalex", "s2")
SKILL_CORPORA = ("github", "skills-sh", "claudskills")

DEFAULT_FETCHERS: dict[str, Fetcher] = {
    "arxiv": fetch_arxiv,
    "openalex": fetch_openalex,
    "s2": fetch_semantic_scholar,
    "github": fetch_github_skills,
    "skills-sh": fetch_skills_sh,
    "claudskills": fetch_claudskills,
}


def default_paper_stems(topic: str) -> list[str]:
    return [
        f"{topic} survey",
        f"{topic} benchmark",
        f"{topic} failure recovery",
        "long-running agent checkpoint",
        "tool-using LLM planning",
        f"{topic} evaluation harness",
        "multi-agent watchdog stuck worker",
        f"{topic} rollback retry",
    ]


def default_skill_stems(topic: str) -> list[str]:
    return [
        topic,
        "supervisor watchdog",
        "long-running agent",
        "progress.md checkpoint",
        "session recover",
        "eval harness",
        "bisect flaky test",
        "agent skills",
    ]


def default_queries(topic: str) -> list[dict[str, str]]:
    topic = topic or "coding agent supervisor recovery"
    out = []
    for q in default_paper_stems(topic):
        for corpus in PAPER_CORPORA:
            out.append({"family": "paper", "corpus": corpus, "query": q})
    for q in default_skill_stems(topic):
        for corpus in SKILL_CORPORA:
            out.append({"family": "skill", "corpus": corpus, "query": q})
    return out


def expand_queries(topic: str, budget: int, problem: str = "") -> list[dict[str, str]]:
    """Build at least `budget` distinct (family, corpus, query) triples.

    Extra stems are still real search strings sent to the corpora. They do
    not invent paper/skill rows.
    """
    topic = (topic or problem or "coding agent supervisor recovery").strip()
    problem = (problem or topic).strip()
    paper_stems = default_paper_stems(topic) + [
        f"{topic} architecture",
        f"{topic} evaluation",
        f"{problem} diagnosis",
        f"{problem} recovery",
        f"{topic} multi-agent coordination",
        f"{topic} tool use failure",
    ]
    skill_stems = default_skill_stems(topic) + [
        f"{topic} skill",
        f"{problem} skill",
        "session supervisor",
        "stuck agent recovery",
        "checkpoint resume",
    ]
    extra = 1
    while len(paper_stems) + len(skill_stems) < budget:
        paper_stems.append(f"{topic} related work {extra}")
        skill_stems.append(f"{topic} agent skill {extra}")
        extra += 1
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(family: str, corpus: str, query: str) -> None:
        key = (family, corpus, query)
        if key in seen:
            return
        seen.add(key)
        out.append({"family": family, "corpus": corpus, "query": query})

    i = 0
    while len(out) < budget:
        add("paper", PAPER_CORPORA[i % len(PAPER_CORPORA)], paper_stems[i % len(paper_stems)])
        if len(out) >= budget:
            break
        add("skill", SKILL_CORPORA[i % len(SKILL_CORPORA)], skill_stems[i % len(skill_stems)])
        i += 1
        if i > budget * 8:
            break
    return out[:budget]


def write_search_log(run_dir, sweep: str = "initial") -> str:
    dest = Path(run_dir) if not isinstance(run_dir, Path) else run_dir
    conn = connect(dest)
    try:
        status = floor_status(conn)
        queries = list_queries(conn)
        papers = [i for i in list_items(conn, "paper") if i.get("kept")]
        skills = [i for i in list_items(conn, "skill") if i.get("kept")]
        gaps = [q for q in queries if q.get("gap")]
    finally:
        conn.close()
    lines = [
        "# Search log",
        "",
        f"- run_id: {dest.name}",
        f"- sweep: {sweep}",
        f"- distinct_queries: {len(queries)}",
        f"- zero_hit_queries: {sum(1 for q in queries if int(q.get('hits') or 0) == 0)}",
        f"- papers_kept: {status['papers_in_db']}",
        f"- skills_kept: {status['skills_in_db']}",
        f"- paper_floor: {status['paper_floor']}",
        f"- skill_floor: {status['skill_floor']}",
        f"- papers_remaining: {status['papers_remaining']}",
        f"- skills_remaining: {status['skills_remaining']}",
        f"- floor_met: {str(status['floor_met']).lower()}",
        f"- gaps: {len(gaps)}",
        f"- store: store.sqlite",
        "",
        "## Queries",
        "",
        "| # | family | corpus | exact_query | hits | notes |",
        "|---|---|---|---|---|---|",
    ]
    for i, q in enumerate(queries, 1):
        notes = (q.get("gap") or "").replace("|", " ")
        lines.append(
            f"| {i} | {q['family']} | {q['corpus']} | {q['query']} | {q['hits']} | {notes or '-'} |"
        )
    if not queries:
        lines.append("| 1 | — | — | — | 0 | no queries yet |")
    lines += [
        "",
        "## Gaps",
        "",
    ]
    if gaps:
        lines.extend(f"- {g['corpus']}: {g['gap']}" for g in gaps)
    else:
        lines.append("- none")
    lines += [
        "",
        "## Kept sample",
        "",
        f"- papers_in_db: {len(papers)} (see LEDGER.md / store.sqlite)",
        f"- skills_in_db: {len(skills)} (see LEDGER.md / store.sqlite)",
        "",
    ]
    path = dest / "SEARCH_LOG.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def fill_store(
    run_dir,
    topic: str = "",
    paper_floor: int = PAPER_FLOOR,
    skill_floor: int = SKILL_FLOOR,
    page_size: int = 50,
    max_pages: int = 20,
    fetchers: dict[str, Fetcher] | None = None,
    queries: list[dict[str, str]] | None = None,
    serves: str = "UNASSIGNED",
    query_budget: int = 0,
    problem: str = "",
    min_new_papers: int = 0,
    min_new_skills: int = 0,
    resume: bool = True,
    sweep: str = "",
) -> dict[str, Any]:
    dest = Path(run_dir) if not isinstance(run_dir, Path) else run_dir
    conn = connect(dest)
    used = fetchers if fetchers is not None else DEFAULT_FETCHERS
    if queries is not None and not query_budget:
        plan = list(queries)
    else:
        plan = list(queries or default_queries(topic))
        if query_budget and len(plan) < query_budget:
            extra = expand_queries(topic or problem, query_budget, problem=problem)
            seen = {(p["family"], p["corpus"], p["query"]) for p in plan}
            for spec in extra:
                key = (spec["family"], spec["corpus"], spec["query"])
                if key not in seen:
                    plan.append(spec)
                    seen.add(key)
    pages = 0
    expansion = query_budget > 0 or min_new_papers > 0 or min_new_skills > 0
    try:
        start = floor_status(conn, paper_floor, skill_floor)
        start_q = start["queries"]
        start_p = start["papers_in_db"]
        start_s = start["skills_in_db"]
        for spec in plan:
            status = floor_status(conn, paper_floor, skill_floor)
            new_q = status["queries"] - start_q
            new_p = status["papers_in_db"] - start_p
            new_s = status["skills_in_db"] - start_s
            if expansion:
                budget_met = (not query_budget or new_q >= query_budget) and (
                    new_p >= min_new_papers and new_s >= min_new_skills
                )
                if budget_met:
                    break
            elif status["floor_met"]:
                break
            fetcher = used.get(spec["corpus"])
            family = spec["family"]
            if fetcher is None:
                log_query(conn, family, spec["corpus"], spec["query"], 0, gap=f"no fetcher for {spec['corpus']}")
                continue
            cursor = get_cursor(conn, family, spec["corpus"], spec["query"]) if resume else {
                "next_offset": 0,
                "exhausted": False,
            }
            if cursor["exhausted"] and resume and not expansion:
                continue
            offset = int(cursor["next_offset"] or 0)
            for _ in range(max_pages):
                status = floor_status(conn, paper_floor, skill_floor)
                remaining = (
                    status["papers_remaining"] if family == "paper" else status["skills_remaining"]
                )
                need_volume = expansion and (
                    (status["queries"] - start_q) < query_budget
                    or (family == "paper" and status["papers_in_db"] - start_p < min_new_papers)
                    or (family == "skill" and status["skills_in_db"] - start_s < min_new_skills)
                )
                if remaining <= 0 and not need_volume:
                    break
                batch = page_size if remaining <= 0 else min(page_size, remaining)
                result = fetcher(spec["query"], offset, batch)
                pages += 1
                hits = result.get("hits") or []
                gap = result.get("gap") or ""
                log_query(conn, family, spec["corpus"], f"{spec['query']}@{offset}", len(hits), gap=gap)
                for item in hits:
                    if item.get("kind") != family:
                        continue
                    item = dict(item)
                    item.setdefault("serves", serves)
                    item.setdefault("source_query", spec["query"])
                    item.setdefault("kept", True)
                    upsert_item(conn, **{k: item[k] for k in (
                        "kind", "url", "title", "corpus", "summary", "purpose",
                        "serves", "kept", "source_query", "external_id",
                    ) if k in item})
                if gap:
                    set_cursor(conn, family, spec["corpus"], spec["query"], offset, exhausted=False)
                    break
                if not hits:
                    set_cursor(conn, family, spec["corpus"], spec["query"], offset, exhausted=True)
                    break
                offset += len(hits)
                set_cursor(conn, family, spec["corpus"], spec["query"], offset, exhausted=False)
            conn.commit()
        status = floor_status(conn, paper_floor, skill_floor)
        status["pages"] = pages
        status["topic"] = topic
        status["query_budget"] = query_budget
        status["queries_this_fill"] = status["queries"] - start_q
        status["papers_added"] = status["papers_in_db"] - start_p
        status["skills_added"] = status["skills_in_db"] - start_s
        status["search_log"] = write_search_log(
            dest, sweep=sweep or ("expansion" if expansion else "initial")
        )
        return status
    finally:
        conn.close()
