#!/usr/bin/env python3
"""Spine: full-history understanding, sqlite floor, route, pause-on-deviate, ledger."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters.act import ActRequest, ActResult  # noqa: E402
from adapters.fill import fill_store  # noqa: E402
from adapters.history import load_full_history  # noqa: E402
from adapters.ledger import render_split_md, write_ledger  # noqa: E402
from adapters.route import align_session, decide_change, write_route  # noqa: E402
from adapters.store import (  # noqa: E402
    PAPER_FLOOR,
    SKILL_FLOOR,
    connect,
    expansion_quota,
    floor_status,
    list_items,
    note_problem,
    seed_items,
    upsert_item,
)
from adapters.understand import write_understanding  # noqa: E402


def jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def fake_fetcher(kind: str):
    def fetch(query: str, offset: int, limit: int) -> dict:
        hits = []
        for i in range(limit):
            n = offset + i + 1
            hits.append(
                {
                    "kind": kind,
                    "url": f"https://example.test/{kind}/{query}/{n}",
                    "title": f"{kind} {n} {query}",
                    "corpus": "fake",
                    "summary": f"objective row {n}",
                    "purpose": "recovery: injected test row",
                    "external_id": f"{kind}-{n}",
                }
            )
        return {"hits": hits, "total": 10_000, "gap": ""}

    return fetch


class SpineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run = self.root / "run"
        self.run.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_floors_are_five_hundred(self) -> None:
        self.assertEqual(PAPER_FLOOR, 500)
        self.assertEqual(SKILL_FLOOR, 500)

    def test_full_history_understanding_uses_early_events(self) -> None:
        rows = []
        rows.append(
            {
                "role": "user",
                "message": {"content": [{"type": "text", "text": "EARLY_GOAL_ALPHA build the parser"}]},
            }
        )
        for i in range(28):
            rows.append(
                {
                    "role": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": f"middle step {i}"},
                            {"type": "tool_use", "name": "Read", "input": {"path": f"f{i}.py"}},
                        ]
                    },
                }
            )
        rows.append(
            {
                "role": "user",
                "message": {"content": [{"type": "text", "text": "LATE_TAIL_OMEGA only the end"}]},
            }
        )
        transcript = jsonl(self.root / "sess" / "sess.jsonl", rows)
        (self.root / "sess" / "notes.md").write_text("# prior plan\nkeep the parser small\n", encoding="utf-8")
        history = load_full_history(self.root / "sess", chunk_events=10)
        self.assertGreaterEqual(history["event_count"], 30)
        self.assertTrue(history["complete"])
        self.assertTrue(history["chunked"])
        self.assertGreaterEqual(len(history["chunks"]), 3)
        result = write_understanding(self.run, history, run_id="run")
        text = Path(result["path"]).read_text(encoding="utf-8")
        self.assertIn("EARLY_GOAL_ALPHA", text)
        self.assertIn("C001", text)
        self.assertIn("tag", text)
        self.assertNotIn("great job", text.lower())
        conn = connect(self.run)
        claims = conn.execute("SELECT COUNT(*) AS n FROM claims").fetchone()["n"]
        conn.close()
        self.assertGreaterEqual(claims, 3)
        self.assertTrue((self.root / "sess" / "notes.md").is_file())
        self.assertTrue(any("notes.md" in s for s in history["sources"]))

    def test_db_schema_insert_query_and_fill_floor(self) -> None:
        conn = connect(self.run)
        self.assertTrue(
            upsert_item(
                conn,
                "paper",
                "https://arxiv.org/abs/0000.00000",
                title="Demo",
                purpose="diagnose: stall",
                summary="why this stalls",
                serves="C001",
            )
        )
        self.assertFalse(
            upsert_item(
                conn,
                "paper",
                "https://arxiv.org/abs/0000.00000",
                title="Demo",
                purpose="diagnose: stall",
            )
        )
        conn.commit()
        conn.close()
        status = fill_store(
            self.run,
            topic="parser",
            paper_floor=12,
            skill_floor=12,
            page_size=6,
            fetchers={"arxiv": fake_fetcher("paper"), "github": fake_fetcher("skill")},
            queries=[
                {"family": "paper", "corpus": "arxiv", "query": "parser"},
                {"family": "skill", "corpus": "github", "query": "parser skill"},
            ],
        )
        self.assertTrue(status["floor_met"])
        self.assertGreaterEqual(status["papers_in_db"], 12)
        self.assertGreaterEqual(status["skills_in_db"], 12)
        self.assertEqual(status["papers_remaining"], 0)
        conn = connect(self.run)
        found = conn.execute(
            "SELECT title FROM items WHERE url=?",
            ("https://arxiv.org/abs/0000.00000",),
        ).fetchone()
        self.assertIsNotNone(found)
        conn.close()

    def test_failed_fetch_is_gap_not_padded(self) -> None:
        def broken(query, offset, limit):
            return {"hits": [], "total": 0, "gap": "arxiv HTTP 503"}

        status = fill_store(
            self.run,
            paper_floor=500,
            skill_floor=500,
            fetchers={"arxiv": broken, "github": broken},
            queries=[
                {"family": "paper", "corpus": "arxiv", "query": "x"},
                {"family": "skill", "corpus": "github", "query": "y"},
            ],
        )
        self.assertFalse(status["floor_met"])
        self.assertEqual(status["papers_in_db"], 0)
        self.assertGreaterEqual(status["gaps"], 1)
        self.assertEqual(status["papers_remaining"], 500)

    def test_route_report_includes_floor_progress(self) -> None:
        write_understanding(
            self.run,
            {
                "kind": "grok-bot",
                "target": "t",
                "complete": True,
                "event_count": 2,
                "chunks": [{"start": 0, "end": 1, "event_count": 2}],
                "events": [
                    {"index": 0, "role": "user", "text": "Build the parser", "tools": [], "errors": []},
                    {"index": 1, "role": "assistant", "text": "reading files", "tools": ["Read"], "errors": []},
                ],
                "notes": [],
            },
            run_id="run",
        )
        seed = [
            {
                "kind": "paper",
                "url": f"https://example.test/p/{i}",
                "title": f"p{i}",
                "purpose": "algorithm: parse",
                "summary": "method",
                "serves": "C001",
            }
            for i in range(3)
        ] + [
            {
                "kind": "skill",
                "url": f"https://example.test/s/{i}",
                "title": f"s{i}",
                "purpose": "tooling: skill",
                "summary": "skill",
                "serves": "C001",
            }
            for i in range(3)
        ]
        conn = connect(self.run)
        seed_items(conn, seed)
        conn.commit()
        conn.close()
        report = write_route(self.run, run_id="run")
        text = Path(report["path"]).read_text(encoding="utf-8")
        self.assertIn("papers_in_db:", text)
        self.assertIn("skills_remaining:", text)
        self.assertIn("M001", text)
        self.assertIn("floor_met:", text)
        self.assertGreaterEqual(len(report["milestones"]), 1)

    def test_on_route_records_only(self) -> None:
        write_route(self.run)
        seen: list[ActRequest] = []

        def act_fn(req: ActRequest) -> ActResult:
            seen.append(req)
            return ActResult(
                action="recorded",
                reason="on-route",
                backend="gate",
                kind=req.kind,
                id=req.id,
                status=req.status,
                payload_summary="record",
            )

        result = align_session(
            self.run,
            posture="on-route",
            next_node="N001",
            kind="cursor-cloud",
            session_id="bc-1",
            status="running",
            act_fn=act_fn,
        )
        self.assertEqual(result["alignment"], "on-route")
        self.assertTrue(result["recorded"])
        self.assertFalse(result["paused"])
        self.assertEqual(seen[0].intent, "record")
        self.assertFalse((self.run / "DIRECTIVES.md").is_file() and "Pause at" in (self.run / "DIRECTIVES.md").read_text(encoding="utf-8"))

    def test_deviate_pauses_at_next_node(self) -> None:
        write_route(self.run)
        seen: list[ActRequest] = []

        def act_fn(req: ActRequest) -> ActResult:
            seen.append(req)
            return ActResult(
                action="sent",
                reason="pause",
                backend="test",
                kind=req.kind,
                id=req.id,
                status=req.status,
                payload_summary="pause",
            )

        result = align_session(
            self.run,
            posture="deviate",
            next_node="N002",
            reason="worker started a new feature slice",
            kind="cursor-cloud",
            session_id="bc-1",
            status="idle",
            act_fn=act_fn,
        )
        self.assertEqual(result["alignment"], "deviate")
        self.assertTrue(result["paused"])
        self.assertEqual(seen[0].intent, "pause")
        text = (self.run / "DIRECTIVES.md").read_text(encoding="utf-8")
        self.assertIn("N002", text)
        self.assertIn("Pause", text)
        self.assertIn("Do not continue the feature", text)

    def test_change_is_db_first_then_web(self) -> None:
        conn = connect(self.run)
        upsert_item(
            conn,
            "paper",
            "https://example.test/rollback",
            title="Rollback study",
            purpose="recovery: rollback the last node",
            summary="supports rollback of the parser node",
            serves="N002",
        )
        conn.commit()
        conn.close()
        supported = decide_change(self.run, "rollback parser node")
        self.assertEqual(supported["source"], "db")
        self.assertTrue(supported["supported"])
        self.assertFalse(supported["web_needed"])
        empty = self.root / "empty"
        empty.mkdir()
        connect(empty).close()
        need_web = decide_change(empty, "unseen exotic failure xyzzy")
        self.assertTrue(need_web["web_needed"])
        self.assertFalse(need_web["supported"])
        self.assertEqual(need_web["source"], "none")
        after_web = decide_change(
            empty,
            "unseen exotic failure xyzzy",
            web_hits=[{"url": "https://example.test/web", "title": "web"}],
        )
        self.assertEqual(after_web["source"], "web")

    def test_recurring_problem_increases_search_quota(self) -> None:
        conn = connect(self.run)
        first = note_problem(conn, "same Read error")
        second = note_problem(conn, "same Read error")
        third = note_problem(conn, "same Read error")
        conn.commit()
        conn.close()
        self.assertEqual(first["count"], 1)
        self.assertEqual(first["queries"], 32)
        self.assertGreater(second["queries"], first["queries"])
        self.assertGreater(third["queries"], second["queries"])
        self.assertGreater(expansion_quota(2)["queries"], 16)
        self.assertGreaterEqual(second["papers"], 8)

    def test_ledger_tags_and_split_md_pros_cons(self) -> None:
        write_route(self.run)
        conn = connect(self.run)
        seed_items(
            conn,
            [
                {
                    "kind": "paper",
                    "url": "https://example.test/p/1",
                    "title": "P",
                    "purpose": "eval: check parser",
                    "summary": "how to know it works",
                    "serves": "N001",
                }
            ],
        )
        conn.commit()
        conn.close()
        paths = write_ledger(self.run, run_id="run")
        ledger = Path(paths["ledger"]).read_text(encoding="utf-8")
        self.assertIn("md_count:", ledger)
        self.assertIn("index:master", ledger)
        self.assertIn("eval: check parser", ledger)
        split = next(Path(paths["nodes"]).glob("*.md")).read_text(encoding="utf-8")
        self.assertIn("## Progress", split)
        self.assertIn("## Pros", split)
        self.assertIn("## Cons", split)
        self.assertIn("## What moved", split)
        rendered = render_split_md(
            {"id": "M001", "node_id": "N001", "title": "Goal", "status": "current", "why": "w"},
            progress="parser tests green",
            moved="added grammar",
            pros="small surface",
            cons="no eval yet",
        )
        self.assertIn("parser tests green", rendered)
        self.assertIn("small surface", rendered)

    def test_cli_history_and_status(self) -> None:
        transcript = jsonl(
            self.root / "t.jsonl",
            [
                {
                    "role": "user",
                    "message": {"content": [{"type": "text", "text": "EARLY_GOAL_ALPHA"}]},
                }
            ],
        )
        hist = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "spine.py"),
                "--json",
                "history",
                "--path",
                str(transcript),
                "--run-dir",
                str(self.run),
            ],
            text=True,
        )
        payload = json.loads(hist)
        self.assertGreaterEqual(payload["events_read"], 1)
        self.assertTrue((self.run / "UNDERSTANDING.md").is_file())
        status = subprocess.check_output(
            [
                sys.executable,
                str(SCRIPT_DIR / "spine.py"),
                "--json",
                "status",
                "--run-dir",
                str(self.run),
            ],
            text=True,
        )
        counts = json.loads(status)
        self.assertEqual(counts["paper_floor"], 500)
        self.assertEqual(counts["skill_floor"], 500)


if __name__ == "__main__":
    unittest.main()
