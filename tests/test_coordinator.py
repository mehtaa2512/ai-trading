import unittest
from unittest.mock import Mock

from tests.test_trial import OPEN, MIN
from trading.agents.decision import Review, Verdict
from trading.orchestration.coordinator import Orchestrator
from trading.storage.daily import strategy_results


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.co = Orchestrator({}, Mock())
        self.addCleanup(self.co.close)
        self.co.news = (OPEN, {})
        self.row = dict(held=True, entry=9900, bid=10000, ask=10001, change_bps=10,
                        signals=[], watchlist="mixed", headlines=[])
        self.previous = Review(OPEN, {"ABC": self.row}, {"ABC": Verdict("HOLD", 70, "test")})
        self.co.reviews["agents"] = self.previous
        self.co.last["agents"] = OPEN

    def test_quiet_hold_defers_until_five_minutes(self):
        self.co.schedule("agents", OPEN+2*MIN, {"ABC": self.row})
        self.assertEqual(self.co.deferred_reviews, 1)
        self.assertFalse(self.co.pending)
        self.co.schedule("agents", OPEN+5*MIN, {"ABC": self.row})
        self.assertIn("agents", self.co.pending)

    def test_changes_bypass_deferral(self):
        for delta in [dict(bid=9975), dict(change_bps=35), dict(cost_bps=10), dict(held=False),
                      dict(signals=["5m momentum"]), dict(watchlist="weak"),
                      dict(headlines=["changed"]), dict(entry=9930)]:
            with self.subTest(delta=delta):
                row = dict(self.row, **delta)
                self.assertFalse(self.co.unchanged_holdings(OPEN+2*MIN, {"ABC": row}))
        self.previous.verdicts["ABC"] = Verdict("SELL", 20, "test")
        self.assertFalse(self.co.unchanged_holdings(OPEN+2*MIN, {"ABC": self.row}))

    def test_combined_signals_count_once(self):
        rows = [{"Strategy":"breakout, rebound", "Realized ($)":0.13, "Day P&L ($)":0.13},
                {"Strategy":"breakout, rebound", "Realized ($)":None, "Day P&L ($)":-0.09}]
        result, = strategy_results(rows)
        self.assertEqual(result["Day P&L ($)"], 0.04)
        self.assertEqual((result["Closed"], result["Wins"], result["Open"]), (1, 1, 1))
