"""Portfolio C v9 must earn a Python nomination before any model approval."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_agents import Model
from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.decision import Review, Verdict
from trading.agents.leadership import NAME
from trading.config.settings import DEFAULTS
from trading.orchestration.coordinator import Orchestrator
from trading.orchestration.pipeline import scan
from trading.orchestration.session import process_quotes
from trading.portfolio.book import portfolio
from trading.storage.journal import connect, initialize
from trading.trial import select_agents_strategy


def samples(i):
    return {s: quote(OPEN+i*MIN, 20+i*(.02 if s == "A" else .01)) for s in "ABCDE"}


class HybridTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(DEFAULTS, agents_strategy="v9")
        self.book = portfolio(self.cfg)

    def step(self, i, review=None, paused=False, **changes):
        rows = samples(i)
        rows.update(changes)
        self.shortlist = {}
        return scan(self.book, rows, OPEN+i*MIN, OPEN, CLOSE, self.cfg, paused,
                    mode="agents", review=review, shortlist=self.shortlist,
                    fractionable=set(rows))

    def nominate(self):
        for i in range(59):
            self.step(i)
            self.assertFalse(self.shortlist)
        self.step(59)
        self.assertEqual(list(self.shortlist), ["A"])
        self.assertEqual(self.shortlist["A"]["signals"], [NAME])
        self.assertGreater(self.shortlist["A"]["hour_gain_bps"], 0)
        self.assertIn("watchlist", self.shortlist["A"])
        self.assertFalse(self.book["holdings"])
        return Review(OPEN+59*MIN, self.shortlist, {"A": Verdict("BUY", 80, "test", priority=1)})

    def test_exact_nomination_required(self):
        review = self.nominate()
        initial = json.dumps(self.book)
        for choice in (None, Review(OPEN+58*MIN, review.evidence, review.verdicts),
                       Review(review.at, review.evidence, {"A": Verdict("BUY", 59, "low")}),
                       Review(review.at, review.evidence, {"A": Verdict("WAIT", 95, "veto")}),
                       Review(review.at, {}, {})):
            self.book = json.loads(initial)
            self.step(60, choice)
            self.assertFalse(self.shortlist)
            self.step(61, review)
            self.assertEqual(self.book["entries"], 0)
        for i, paused, changes in [(60, True, {}), (61, False, {}), (60, False, {"A": None}),
                                   (60, False, {"A": quote(OPEN+60*MIN, 21.3)}),
                                   (60, False, {"B": None})]:
            self.book = json.loads(initial)
            self.step(i, review, paused, **changes)
            self.assertEqual(self.book["entries"], 0)

    def test_python_exits_and_no_repeat_after_restart(self):
        review = self.nominate()
        self.step(60, review)
        self.assertEqual(list(self.book["holdings"]), ["A"])
        self.assertFalse(self.shortlist)
        self.book = json.loads(json.dumps(self.book))
        sell = Review(OPEN+60*MIN, {"A": dict(held=True, entry=self.book["holdings"]["A"]["entry"],
                                               bid=2120)}, {"A": Verdict("SELL", 10, "test")})
        self.assertEqual(self.step(61, sell)[0][1], "HOLD")
        self.assertEqual(self.step(62, paused=True)[0][2], "emergency stop")
        for i in range(63, 90):
            self.step(i)
        self.assertEqual(len(self.shortlist), 1)
        self.assertNotIn("A", self.shortlist)
        self.assertEqual(self.book["leadership"]["traded"], ["A"])

    def test_limit_at_fill_and_trailing_exit_without_model(self):
        approval = self.nominate()
        saved = json.dumps(self.book)
        self.book["entries"] = self.cfg["entries"]
        self.assertEqual(self.step(60, approval)[0][2], "entry limit")
        self.assertFalse(self.book["holdings"])
        self.book = json.loads(saved)
        self.step(60, approval)
        self.assertEqual(self.step(61, A=quote(OPEN+61*MIN, 21.60))[0][1], "HOLD")
        self.assertEqual(self.step(62, A=quote(OPEN+62*MIN, 21.45))[0][2], "trailing stop")

    def test_changed_headlines_invalidate_nomination(self):
        review = self.nominate()
        review.evidence["A"]["headlines"] = []
        co = Orchestrator({}, Model())
        self.addCleanup(co.close)
        co.reviews["agents"] = review
        co.news = (OPEN+60*MIN, {"A": [{"headline": "New event"}]})
        active = co.active_review("agents", OPEN+60*MIN)
        self.assertIsNone(active)
        self.assertEqual(self.step(60, active)[0][2], "no matching fresh review")
        self.assertFalse(self.book["holdings"])

    def test_policy_persistence_and_review_journal(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        db = connect(root)
        self.addCleanup(db.close)
        initialize(db, [(OPEN, CLOSE)], DEFAULTS)
        self.assertEqual(select_agents_strategy(db, None), "v8")
        self.assertEqual(select_agents_strategy(db, "v9"), "v9")
        co = Orchestrator({"agents": db}, Model())
        self.addCleanup(co.close)
        co.start_trial(root, DEFAULTS, [(OPEN, CLOSE)])
        for i in range(61):
            co.news = (OPEN+i*MIN, {})
            process_quotes(co, OPEN+i*MIN, samples(i))
            if i == 59:
                co.pending["agents"][0].result(timeout=3)
        self.assertEqual(db.execute("SELECT symbol,review_at FROM entry_reviews").fetchall(),
                         [("A", (OPEN+59*MIN).isoformat())])
        self.assertEqual(db.execute("SELECT model FROM assessments").fetchall(),
                         [("fixture · paper-v9",)])
        self.assertEqual(select_agents_strategy(db, None), "v9")
        with self.assertRaises(SystemExit):
            select_agents_strategy(db, "v8")
