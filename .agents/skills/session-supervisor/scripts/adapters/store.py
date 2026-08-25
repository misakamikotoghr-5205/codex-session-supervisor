"""Local supervisor database. SQLite under .supervisor/<run-id>/store.sqlite."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .common import collapse, redact

SCHEMA_VERSION = "1"
PAPER_FLOOR = 500
SKILL_FLOOR = 500
ALLOWED_PURPOSES = (
    "diagnose",
    "algorithm",
    "eval",
    "harness",
    "recovery",
    "tooling",
    "architecture",
    "negative",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS queries (
  id INTEGER PRIMARY KEY,
  utc TEXT NOT NULL,
  family TEXT NOT NULL,
  corpus TEXT NOT NULL,
  query TEXT NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0,
  gap TEXT,
  UNIQUE(family, corpus, query)
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  external_id TEXT,
  url TEXT NOT NULL,
  title TEXT,
  corpus TEXT,
  summary TEXT,
  purpose TEXT,
  serves TEXT,
  kept INTEGER NOT NULL DEFAULT 1,
  source_query TEXT,
  UNIQUE(kind, url)
);
CREATE TABLE IF NOT EXISTS claims (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  tag TEXT NOT NULL,
  evidence TEXT
);
CREATE TABLE IF NOT EXISTS milestones (
  id TEXT PRIMARY KEY,
  node_id TEXT,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  md_path TEXT,
  why TEXT,
  cited TEXT
);
CREATE TABLE IF NOT EXISTS mds (
  path TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  tag TEXT NOT NULL,
  explanation TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS problems (
  key TEXT PRIMARY KEY,
  count INTEGER NOT NULL DEFAULT 1,
  last_utc TEXT,
  last_quota INTEGER
);
CREATE TABLE IF NOT EXISTS cursors (
  family TEXT NOT NULL,
  corpus TEXT NOT NULL,
  query TEXT NOT NULL,
  next_offset INTEGER NOT NULL DEFAULT 0,
  exhausted INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(family, corpus, query)
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_path(run_dir: Path) -> Path:
    return Path(run_dir) / "store.sqlite"


def connect(run_dir: Path) -> sqlite3.Connection:
    dest = store_path(run_dir)
    dest.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(dest))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES(?, ?)",
        ("schema_version", SCHEMA_VERSION),
    )
    conn.commit()
    return conn


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def log_query(
    conn: sqlite3.Connection,
    family: str,
    corpus: str,
    query: str,
    hits: int,
    gap: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO queries(utc, family, corpus, query, hits, gap)
        VALUES(?, ?, ?, ?, ?, ?)
        ON CONFLICT(family, corpus, query) DO UPDATE SET
          utc=excluded.utc, hits=excluded.hits, gap=excluded.gap
        """,
        (utc_now(), family, corpus, query, int(hits), redact(gap) if gap else None),
    )


def upsert_item(
    conn: sqlite3.Connection,
    kind: str,
    url: str,
    title: str = "",
    corpus: str = "",
    summary: str = "",
    purpose: str = "",
    serves: str = "",
    kept: bool = True,
    source_query: str = "",
    external_id: str = "",
) -> bool:
    """Insert a paper/skill. Dedup by kind+url. Returns True if newly inserted."""
    if not url or not url.strip():
        return False
    primary = (purpose or "").split(":")[0].strip().lower()
    if kept and primary not in ALLOWED_PURPOSES:
        kept = False
        summary = collapse(f"{summary} rejected: missing purpose tag".strip(), 240)
    before = conn.execute(
        "SELECT 1 FROM items WHERE kind=? AND url=?", (kind, url.strip())
    ).fetchone()
    conn.execute(
        """
        INSERT INTO items(kind, external_id, url, title, corpus, summary, purpose, serves, kept, source_query)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(kind, url) DO UPDATE SET
          title=excluded.title,
          summary=excluded.summary,
          purpose=excluded.purpose,
          serves=excluded.serves,
          kept=excluded.kept,
          source_query=excluded.source_query
        """,
        (
            kind,
            external_id,
            url.strip(),
            collapse(title, 200),
            corpus,
            collapse(redact(summary), 240),
            purpose,
            serves,
            1 if kept else 0,
            source_query,
        ),
    )
    return before is None


def count_items(conn: sqlite3.Connection, kind: str, kept: bool | None = True) -> int:
    if kept is None:
        row = conn.execute("SELECT COUNT(*) AS n FROM items WHERE kind=?", (kind,)).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM items WHERE kind=? AND kept=?",
            (kind, 1 if kept else 0),
        ).fetchone()
    return int(row["n"])


def floor_status(
    conn: sqlite3.Connection,
    paper_floor: int = PAPER_FLOOR,
    skill_floor: int = SKILL_FLOOR,
) -> dict[str, Any]:
    papers = count_items(conn, "paper", kept=True)
    skills = count_items(conn, "skill", kept=True)
    gaps = conn.execute(
        "SELECT COUNT(*) AS n FROM queries WHERE gap IS NOT NULL AND gap != ''"
    ).fetchone()["n"]
    return {
        "papers_in_db": papers,
        "skills_in_db": skills,
        "paper_floor": paper_floor,
        "skill_floor": skill_floor,
        "papers_remaining": max(0, paper_floor - papers),
        "skills_remaining": max(0, skill_floor - skills),
        "floor_met": papers >= paper_floor and skills >= skill_floor,
        "gaps": int(gaps),
        "queries": int(conn.execute("SELECT COUNT(*) AS n FROM queries").fetchone()["n"]),
    }


def search_support(conn: sqlite3.Connection, problem: str, limit: int = 20) -> list[dict[str, Any]]:
    tokens = [t.lower() for t in (problem or "").split() if len(t) > 2]
    rows = conn.execute(
        """
        SELECT kind, url, title, purpose, summary, serves, kept
        FROM items WHERE kept=1
        ORDER BY id ASC
        """
    ).fetchall()
    hits: list[dict[str, Any]] = []
    for row in rows:
        blob = " ".join(
            [
                row["title"] or "",
                row["summary"] or "",
                row["purpose"] or "",
                row["serves"] or "",
                row["url"] or "",
            ]
        ).lower()
        if tokens and not any(token in blob for token in tokens):
            continue
        if (row["purpose"] or "").split(":")[0] not in {
            "recovery",
            "architecture",
            "algorithm",
            "negative",
            "diagnose",
            "harness",
        }:
            continue
        hits.append(dict(row))
        if len(hits) >= limit:
            break
    return hits


def note_problem(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    norm = collapse((key or "unknown").lower(), 120)
    row = conn.execute("SELECT count FROM problems WHERE key=?", (norm,)).fetchone()
    count = int(row["count"]) + 1 if row else 1
    quota = expansion_quota(count)
    conn.execute(
        """
        INSERT INTO problems(key, count, last_utc, last_quota)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
          count=excluded.count, last_utc=excluded.last_utc, last_quota=excluded.last_quota
        """,
        (norm, count, utc_now(), quota["queries"]),
    )
    quota["count"] = count
    quota["key"] = norm
    return quota


def expansion_quota(repeat_count: int) -> dict[str, int]:
    """Recurring problems get a larger quota. Never sit at the old 16-query expansion."""
    n = max(1, int(repeat_count))
    queries = 32 * (2 ** (n - 1))
    return {
        "queries": queries,
        "papers": max(8, queries // 4),
        "skills": max(8, queries // 4),
    }


def upsert_claim(
    conn: sqlite3.Connection,
    claim_id: str,
    kind: str,
    text: str,
    tag: str,
    evidence: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO claims(id, kind, text, tag, evidence)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          kind=excluded.kind, text=excluded.text, tag=excluded.tag, evidence=excluded.evidence
        """,
        (claim_id, kind, collapse(redact(text), 400), tag, collapse(evidence, 240)),
    )


def list_claims(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM claims ORDER BY id").fetchall()]


def upsert_milestone(
    conn: sqlite3.Connection,
    milestone_id: str,
    title: str,
    status: str,
    node_id: str = "",
    md_path: str = "",
    why: str = "",
    cited: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO milestones(id, node_id, title, status, md_path, why, cited)
        VALUES(?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          node_id=excluded.node_id,
          title=excluded.title,
          status=excluded.status,
          md_path=excluded.md_path,
          why=excluded.why,
          cited=excluded.cited
        """,
        (milestone_id, node_id, title, status, md_path, why, cited),
    )


def list_milestones(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM milestones ORDER BY id").fetchall()]


def upsert_md(
    conn: sqlite3.Connection,
    path: str,
    kind: str,
    tag: str,
    explanation: str,
) -> None:
    conn.execute(
        """
        INSERT INTO mds(path, kind, tag, explanation, updated_at)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(path) DO UPDATE SET
          kind=excluded.kind, tag=excluded.tag, explanation=excluded.explanation, updated_at=excluded.updated_at
        """,
        (path, kind, tag, explanation, utc_now()),
    )


def list_mds(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM mds ORDER BY path").fetchall()]


def list_items(conn: sqlite3.Connection, kind: str | None = None) -> list[dict[str, Any]]:
    if kind:
        rows = conn.execute(
            "SELECT * FROM items WHERE kind=? ORDER BY id", (kind,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM items ORDER BY kind, id").fetchall()
    return [dict(r) for r in rows]


def list_queries(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM queries ORDER BY id").fetchall()]


def get_cursor(
    conn: sqlite3.Connection, family: str, corpus: str, query: str
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT next_offset, exhausted FROM cursors WHERE family=? AND corpus=? AND query=?",
        (family, corpus, query),
    ).fetchone()
    if not row:
        return {"next_offset": 0, "exhausted": False}
    return {"next_offset": int(row["next_offset"]), "exhausted": bool(row["exhausted"])}


def set_cursor(
    conn: sqlite3.Connection,
    family: str,
    corpus: str,
    query: str,
    next_offset: int,
    exhausted: bool = False,
) -> None:
    conn.execute(
        """
        INSERT INTO cursors(family, corpus, query, next_offset, exhausted)
        VALUES(?, ?, ?, ?, ?)
        ON CONFLICT(family, corpus, query) DO UPDATE SET
          next_offset=excluded.next_offset,
          exhausted=excluded.exhausted
        """,
        (family, corpus, query, int(next_offset), 1 if exhausted else 0),
    )


def seed_items(conn: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    added = 0
    for row in rows:
        if upsert_item(
            conn,
            kind=row["kind"],
            url=row["url"],
            title=row.get("title") or "",
            corpus=row.get("corpus") or "",
            summary=row.get("summary") or "",
            purpose=row.get("purpose") or "",
            serves=row.get("serves") or "",
            kept=bool(row.get("kept", True)),
            source_query=row.get("source_query") or "",
            external_id=row.get("external_id") or "",
        ):
            added += 1
    return added
