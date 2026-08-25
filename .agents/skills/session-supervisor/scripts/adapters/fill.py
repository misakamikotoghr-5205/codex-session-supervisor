"""Fill the local store toward the 500 paper + 500 skill floor.

Do not invent rows. Failed fetches are gaps. Batching is required.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .common import collapse
from .store import (
    PAPER_FLOOR,
    SKILL_FLOOR,
    connect,
    floor_status,
    log_query,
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
        url = work.get("doi") or work.get("id") or ""
        if url and not str(url).startswith("http"):
            url = f"https://doi.org/{url}" if not str(url).startswith("10.") else f"https://doi.org/{url}"
        if work.get("id"):
            url = work.get("primary_location", {}).get("landing_page_url") or work["id"]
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


DEFAULT_FETCHERS: dict[str, Fetcher] = {
    "arxiv": fetch_arxiv,
    "openalex": fetch_openalex,
    "github": fetch_github_skills,
}


def default_queries(topic: str) -> list[dict[str, str]]:
    topic = topic or "coding agent supervisor recovery"
    papers = [
        f"{topic} survey",
        f"{topic} benchmark",
        f"{topic} failure recovery",
        f"long-running agent checkpoint",
        f"tool-using LLM planning",
        f"{topic} evaluation harness",
        f"multi-agent watchdog stuck worker",
        f"{topic} rollback retry",
    ]
    skills = [
        f"{topic}",
        "supervisor watchdog",
        "long-running agent",
        "progress.md checkpoint",
        "session recover",
        "eval harness",
        "bisect flaky test",
        "agent skills",
    ]
    out = []
    for q in papers:
        out.append({"family": "paper", "corpus": "arxiv", "query": q})
        out.append({"family": "paper", "corpus": "openalex", "query": q})
    for q in skills:
        out.append({"family": "skill", "corpus": "github", "query": q})
    return out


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
) -> dict[str, Any]:
    conn = connect(run_dir)
    used = fetchers if fetchers is not None else DEFAULT_FETCHERS
    plan = queries or default_queries(topic)
    pages = 0
    try:
        for spec in plan:
            status = floor_status(conn, paper_floor, skill_floor)
            if status["floor_met"]:
                break
            fetcher = used.get(spec["corpus"])
            family = spec["family"]
            if fetcher is None:
                log_query(conn, family, spec["corpus"], spec["query"], 0, gap=f"no fetcher for {spec['corpus']}")
                continue
            offset = 0
            for _ in range(max_pages):
                status = floor_status(conn, paper_floor, skill_floor)
                remaining = (
                    status["papers_remaining"] if family == "paper" else status["skills_remaining"]
                )
                if remaining <= 0:
                    break
                result = fetcher(spec["query"], offset, min(page_size, remaining))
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
                if gap or not hits:
                    break
                offset += len(hits)
            conn.commit()
        status = floor_status(conn, paper_floor, skill_floor)
        status["pages"] = pages
        status["topic"] = topic
        return status
    finally:
        conn.close()
