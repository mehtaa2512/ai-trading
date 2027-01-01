import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading.orchestration.pipeline import scan
from trading.agents.decision import DecisionAgent, Review, Verdict
from trading.orchestration.coordinator import Orchestrator
from trading.config.settings import MODES
from trading.orchestration.session import process_quotes
from trading.storage.journal import connect, initialize
from tests.test_trial import OPEN, CLOSE, MIN, quote, entered, LARGE_BOOK


class Model:
    name = "fixture"

    def review(self, evidence):
        return {"reviews": [
            dict(symbol=s, action="SELL" if o["held"] else "BUY",
                 score=90 if s == "MSFT" else 70, reason="test",
                 **(dict(sentiment="unknown", citation=0, research="No catalyst", priority=1)
                    if "headlines" in o else {}))
            for s,o in evidence.items()]}


class AgentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dbs = {}
        for mode in MODES:
            db = connect(Path(folder.name)/mode)
            self.addCleanup(db.close)
            initialize(db, [(OPEN, CLOSE)], dict(LARGE_BOOK, positions=1))
            self.dbs[mode] = db
        self.co = Orchestrator(self.dbs, Model())
        self.addCleanup(self.co.close)

    def book(self, mode):
        return json.loads(self.dbs[mode].execute("SELECT book FROM trial").fetchone()[0])

    def flush(self, at):
        for future, _, _ in self.co.pending.values():
            future.result(timeout=3)
        self.co.collect(at)

    def cycle(self, i):
        at = OPEN+i*MIN
        raw = {"AAPL": quote(at, 50 if i < 15 else 50.5),
               "MSFT": quote(at, 50 if i < 15 else 50.3)}
        raw.update({s: quote(at) for s in ("IBM", "AMD", "INTC")})
        process_quotes(self.co, at, raw)
        self.flush(at)

    def test_comparison_and_rotation(self):
        at = OPEN + 14*MIN
        with patch("trading.market_data.alpaca.news", return_value=[
                dict(created_at=at.isoformat(), symbols=["MSFT"], headline="Test earnings")]):
            self.co.research_cycle(at, ("AAPL", "MSFT"))
            self.flush(at)
        for i in range(16):
            self.cycle(i)
        self.assertIn("AAPL", self.book("rules")["holdings"])
        self.assertFalse(self.book("agents")["holdings"])
        self.assertNotIn("headlines", self.co.reviews["review"].evidence["MSFT"])
        self.assertEqual(self.co.reviews["agents"].evidence["MSFT"]["headlines"][0]["headline"],
                         "Test earnings")
        self.cycle(16)
        self.assertIn("AAPL", self.book("review")["holdings"])
        self.assertIn("MSFT", self.book("agents")["holdings"])
        self.cycle(17)
        self.cycle(18)
        self.assertEqual(list(self.book("agents")["holdings"]), ["AAPL"])
        self.assertLess(self.book("agents")["realized"], 0)
        self.assertEqual(self.book("agents")["entries"], 2)

    def test_failure_isolation(self):
        self.co.decision.model.review = lambda evidence: {"reviews": []}
        for i in range(15):
            self.cycle(i)
        at = OPEN+15*MIN
        process_quotes(self.co, at, {"AAPL": quote(at, 50.5)})
        with self.assertRaises(ValueError):
            self.co.pending["review"][0].result(timeout=3)
        self.co.collect(at)
        self.assertEqual(self.dbs["review"].execute("SELECT error FROM assessments").fetchone()[0],
                         "ValueError")
        self.assertIn("AAPL", self.book("rules")["holdings"])
        for mode in ["review", "agents"]:
            self.assertFalse(self.book(mode)["holdings"])

    def test_invalid_reviews(self):
        agent = DecisionAgent(Model())
        for invalid in [dict(symbol="TSLA"), dict(score=True), dict(action="SELL"),
                        dict(shares=100), dict(score=101)]:
            row = dict(symbol="MSFT", action="BUY", score=80, reason="test")
            row.update(invalid)
            agent.model.review = lambda e: {"reviews": [row]}
            with self.assertRaises(ValueError):
                agent.evaluate({"MSFT": {"held": False}})

    def test_stale_review_and_price_drift(self):
        evidence = {"MSFT": dict(held=False, entry=None, bid=10000, signals=["breakout"])}
        review = Review(OPEN, evidence, {"MSFT": Verdict("BUY", 90, "test")})
        self.assertIsNone(review.match("MSFT", evidence["MSFT"], None, OPEN+6*MIN))
        self.assertIsNone(review.match("MSFT", dict(evidence["MSFT"], bid=10100), None, OPEN))

    def test_emergency_exit_without_model(self):
        book = entered()
        at = OPEN+16*MIN
        events = scan(book, {"AAPL":quote(at, 50.5)}, at, OPEN, CLOSE, LARGE_BOOK,
                      True, mode="agents")
        self.assertEqual(events[0][1:3], ("SELL", "emergency stop"))
        self.assertFalse(book["holdings"])

    def test_comparison_dashboard(self):
        from streamlit.testing.v1 import AppTest
        from trading.storage.journal import log
        root = Path(self.dbs["rules"].execute("PRAGMA database_list").fetchone()[2]).parent
        log(self.dbs["agents"], OPEN, "tools", "fixture", {},
            [dict(name="get_company_news", symbol="AAPL", status="ok", source="Alpaca", elapsed_ms=42)])
        # The launcher stores portfolio B and C in subdirectories of A.
        for mode in ("agents", "review"):
            log(self.dbs[mode], OPEN, mode, "fixture", {},
                {"AAPL": dict(action="WAIT", score=12, reason="test")})
            (root.parent/mode).rename(root/mode)
        with patch("trading.config.settings.ROOT", root):
            app = AppTest.from_file("../dashboard.py").run(timeout=60)
            self.assertFalse(app.exception)
            self.assertEqual(app.radio[0].value, "agents")
            self.assertEqual(len(app.expander), 3)
            app.checkbox(key="tools_all_days").check().run(timeout=30)
            self.assertFalse(app.exception)
            self.assertTrue(any("Tool calls and decisions" in e.label for e in app.expander))
