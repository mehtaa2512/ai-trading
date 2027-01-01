import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_tools import call
from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.decision import Review, Verdict
from trading.agents.tools import ResearchTools
from trading.config.settings import DEFAULTS
from trading.orchestration.session import tick
from trading.storage.journal import connect, initialize, log
from trading.storage.tool_usage import usage


class ToolUsageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = connect(Path(folder.name))
        self.addCleanup(self.db.close)
        initialize(self.db, [(OPEN, CLOSE)], DEFAULTS)

    @patch("trading.market_data.fundamentals.calendar", return_value={"AAPL": "2026-12-15"})
    def test_calendar_shared_cache_and_review_failure(self, calendar):
        calls = [call("get_earnings_calendar", symbol=s) for s in ("AAPL", "MSFT", "MSFT")]
        trace = ResearchTools(True).execute(calls, ["AAPL", "MSFT"], OPEN, {})
        calendar.assert_called_once()
        log(self.db, OPEN, "tools", "qwen", {}, trace)
        log(self.db, OPEN, "agents", "qwen", {}, {}, "TimeoutError")
        report = usage(self.db)
        self.assertEqual((report["failed"], report["fmp"]), (1, 1))
        self.assertEqual(report["errors"], {"TimeoutError":1})
        self.assertFalse(report["decisions"])
        row = next(r for r in report["summary"] if r["calls"])
        self.assertEqual([row[k] for k in ("reviews","calls","ok","empty","cached")], [1,2,1,1,1])
        self.assertIsNotNone(row["avg_ms"])
        self.assertFalse(usage(self.db, "2026-12-15")["calls"])

    def test_entry_review_scope_and_realized_result(self):
        def snapshot(at, price):
            return {"AAPL": quote(at, price), **{s: quote(at) for s in ("IBM", "AMD", "MSFT", "F")}}

        for i in range(15):
            at = OPEN+i*MIN
            tick(self.db, at, snapshot(at, 10), mode="agents")
        review = Review(at, {"AAPL": dict(held=False, entry=None, signals=["15m breakout"], bid=1010)},
                        {"AAPL": Verdict("BUY", 90, "test", priority=3)})
        log(self.db, at, "tools", "qwen", {}, [
            dict(name="get_company_news", symbol="MSFT", status="ok"),
            dict(name="get_market_sentiment", symbol=None, status="ok")])
        log(self.db, at, "agents", "qwen", {}, {"AAPL": {"action":"BUY", "score":90}, "MSFT":{"action":"WAIT"}})
        tick(self.db, at+MIN, snapshot(at+MIN, 10.1), mode="agents", review=review)
        report = usage(self.db)
        self.assertEqual([r["symbol"] for r in report["decisions"] if r["eligible"]], ["AAPL"])
        self.assertEqual([r["symbol"] for r in report["decisions"] if r["bought"]], ["AAPL"])
        other, market = report["calls"]
        self.assertEqual((other["buys"], market["buys"]), (0, 1))
        self.assertIsNone(market["pnl_usd"])
        tick(self.db, at+2*MIN, {"AAPL": quote(at+2*MIN, 9.9)}, mode="agents")
        pnl = self.db.execute("SELECT pnl_cents FROM decisions WHERE action='SELL'").fetchone()[0]
        self.assertLess(pnl, 0)
        self.assertEqual(usage(self.db)["calls"][1]["pnl_usd"], pnl/100)
