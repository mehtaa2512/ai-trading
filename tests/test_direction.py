import csv
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.allocation import AllocationAgent
from trading.agents.decision import Review, Verdict
from trading.agents.direction import DirectionAgent
from trading.config.settings import DEFAULTS
from trading.orchestration.pipeline import scan
from trading.orchestration.session import tick
from trading.portfolio.book import portfolio
from trading.storage.journal import connect, initialize
from trading.storage.reports import report


class DirectionTests(unittest.TestCase):
    def setUp(self):
        self.book = portfolio(DEFAULTS)
        self.shortlist = {}
        for i in range(15):
            self.step(i, 40)

    def step(self, i, price, peers=40, review=None, mode="agents"):
        at = OPEN+i*MIN
        raw = {s: quote(at, peers) if peers else None for s in ("IBM", "AMD", "F", "INTC")}
        raw["AAPL"] = quote(at, price)
        self.shortlist = {}
        events = scan(self.book, raw, at, OPEN, CLOSE, DEFAULTS, mode=mode,
                      shortlist=self.shortlist, review=review)
        return next(e for e in events if e[0] == "AAPL")

    def approval(self):
        self.step(15, 40.4)
        self.assertEqual(self.shortlist["AAPL"]["watchlist"], "mixed")
        return Review(OPEN+15*MIN, self.shortlist, {"AAPL": Verdict("BUY", 90, "test")})

    def test_fill_rechecks_direction_and_coverage(self):
        review = self.approval()
        self.assertEqual(self.step(16, 40.45, 39, review)[2], "weak watchlist")
        self.assertEqual(self.step(17, 40.46, None, review)[2], "insufficient market coverage")
        self.assertEqual(self.book["cash"], DEFAULTS["capital"])

    def test_strength_and_costs(self):
        self.assertEqual(self.step(15, 40.01)[2], "momentum below twice costs")
        self.assertFalse(self.shortlist)
        rows = {"A": dict(change_bps=41, net_strength_bps=10),
                "B": dict(change_bps=40, net_strength_bps=20)}
        self.assertEqual(AllocationAgent.rank(rows, rows), ["B", "A"])
        self.assertTrue(DirectionAgent.block(dict(watchlist="mixed", change_bps=40,
                                                  cost_bps=10, net_strength_bps=-1)))

    def test_trailing_stop_survives_reload_and_missing_quotes(self):
        self.assertEqual(self.step(16, 40.45, review=self.approval())[1], "BUY")
        self.assertEqual(self.step(17, 40.9)[1], "HOLD")
        self.book = json.loads(json.dumps(self.book))
        self.assertEqual(self.step(18, 40.85)[1], "HOLD")
        self.assertEqual(self.step(19, 40.75, None)[2], "trailing stop")
        self.assertGreater(self.book["realized"], 0)

    def test_mandatory_stop_wins(self):
        self.step(16, 40.45, review=self.approval())
        self.step(17, 40.9)
        self.assertEqual(self.step(18, 39)[2], "stop")

    def test_rejection_export_with_no_purchases(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = connect(root)
            try:
                initialize(db, [(OPEN, CLOSE)], DEFAULTS)
                for i in [*range(17), 30, 32]:
                    at = OPEN+i*MIN
                    tick(db, at, {"AAPL": quote(at, 40+i/10)}, mode="agents")
                tick(db, CLOSE)
                report(db, root)
                with (root/str(OPEN.date())/"rejections.csv").open() as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(rows[0]["Sell cents +15m"], "4299")
                self.assertEqual(rows[1]["Status"], "missing quote")
                self.assertEqual(rows[1]["Return %"], "")
            finally:
                db.close()
