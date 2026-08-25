#!/usr/bin/env python3
"""Check that OVERVIEW.md has the required supervisor tables."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REQUIRED_HEADINGS = [
    "## Goal",
    "## Status",
    "## Stuck verdict",
    "## Nodes",
    "## Papers",
    "## Skills",
    "## Blockers and remedies",
    "## Search volume",
]


def table_rows(section: str) -> list[str]:
    rows = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        if re.match(r"^\|\s*-+", line):
            continue
        if re.match(r"^\|\s*id\s*\|", line) or re.match(r"^\|\s*title\s*\|", line) or re.match(
            r"^\|\s*name\s*\|", line
        ):
            continue
        rows.append(line)
    return rows


def split_sections(text: str) -> dict[str, str]:
    parts = re.split(r"\n(?=## )", text)
    out: dict[str, str] = {}
    for part in parts:
        first = part.splitlines()[0].strip() if part.strip() else ""
        out[first] = part
    return out


ALLOWED_PURPOSES = {
    "diagnose",
    "algorithm",
    "eval",
    "harness",
    "recovery",
    "tooling",
    "architecture",
    "negative",
}

TARGET_KINDS = {
    "codex-rollout",
    "cursor-cloud",
    "cursor-local",
    "claude-code",
    "grok-build",
    "grok-agent",
    "workspace-only",
}

KIND_LINE_RE = re.compile(
    r"(?:^|\n)(?:-\s*)?(?:main_session_kind|kind)\s*:\s*`?([A-Za-z0-9_-]+)`?",
    re.I,
)


def cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


def paper_or_skill_ok(row: str, kind: str) -> str | None:
    cols = cells(row)
    if len(cols) < 4:
        return f"{kind} row has too few columns"
    title, url, purpose = cols[0], cols[1], cols[2]
    if not title:
        return f"{kind} row missing title/name"
    if not url.startswith("http"):
        return f"{kind} row missing url"
    primary = purpose.split(":")[0].split("|")[0].strip().lower()
    if primary not in ALLOWED_PURPOSES:
        return f"{kind} row '{title}' missing a single purpose tag"
    if purpose.count("|") >= 3:
        return f"{kind} row '{title}' still has the purpose enum placeholder"
    return None


def validate_target(path: Path) -> list[str]:
    if not path.is_file():
        return [f"missing target {path}"]
    text = path.read_text(encoding="utf-8")
    match = KIND_LINE_RE.search(text)
    if not match:
        return ["TARGET.md missing kind:"]
    kind = match.group(1)
    if kind not in TARGET_KINDS:
        return [f"TARGET.md kind '{kind}' is not an implemented adapter"]
    if kind == "workspace-only" and "workspace" not in text.lower():
        return ["workspace-only TARGET.md must say that no transcript was reachable"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate supervisor OVERVIEW.md")
    parser.add_argument("overview")
    parser.add_argument("--strict-search-counts", action="store_true")
    parser.add_argument("--target", help="Also validate TARGET.md kind")
    args = parser.parse_args()

    path = Path(args.overview)
    if not path.is_file():
        print(f"missing {path}", file=sys.stderr)
        return 1
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    for heading in REQUIRED_HEADINGS:
        if heading not in text:
            errors.append(f"missing heading {heading}")
    kind_match = KIND_LINE_RE.search(text)
    if kind_match and kind_match.group(1) not in TARGET_KINDS:
        errors.append(f"main_session_kind '{kind_match.group(1)}' is not an implemented adapter")
    if args.target:
        errors.extend(validate_target(Path(args.target)))

    sections = split_sections(text)
    papers = table_rows(sections.get("## Papers", ""))
    skills = table_rows(sections.get("## Skills", ""))
    nodes = table_rows(sections.get("## Nodes", ""))

    if not nodes:
        errors.append("nodes table has no data rows")
    if not papers:
        errors.append("papers table has no kept rows")
    if not skills:
        errors.append("skills table has no kept rows")
    for i, row in enumerate(papers, 1):
        err = paper_or_skill_ok(row, "papers")
        if err:
            errors.append(f"papers row {i}: {err}")
    for i, row in enumerate(skills, 1):
        err = paper_or_skill_ok(row, "skills")
        if err:
            errors.append(f"skills row {i}: {err}")

    if args.strict_search_counts:
        m_q = re.search(r"initial_queries:\s*(\d+)", text)
        m_p = re.search(r"papers_kept:\s*(\d+)", text)
        m_s = re.search(r"skills_kept:\s*(\d+)", text)
        if not m_q or int(m_q.group(1)) < 24:
            errors.append("initial_queries must be >= 24 after the first sweep")
        if not m_p or int(m_p.group(1)) < 6:
            errors.append("papers_kept must be >= 6 after the first sweep")
        if not m_s or int(m_s.group(1)) < 6:
            errors.append("skills_kept must be >= 6 after the first sweep")

    if errors:
        print("INVALID")
        for e in errors:
            print(f"- {e}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
