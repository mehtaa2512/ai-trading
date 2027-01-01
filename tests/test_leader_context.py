"""C v9.1 adds evidence without changing the half-hour selection or exit policy."""
import json
import tempfile
import unittest
from math import ceil
from pathlib import Path
from unittest.mock import patch

from tests.test_agents import Model
from tests.test_hybrid import samples
from tests.test_intraday import bars
from tests.test_trial import OPEN, CLOSE, MIN
from trading.agents.leader_context import add_bars, price_context
from trading.agents.risk import EXIT_WINDOW_SECONDS
from trading.config.settings import DEFAULTS
from trading.models import prompts
from trading.models.ollama import Ollama
from trading.orchestration.coordinator import Orchestrator
from trading.orchestration.pipeline import scan
from trading.orchestration.session import process_quotes
from trading.portfolio.book import portfolio
from trading.storage.journal import connect, initialize
from trading.storage.leader_reviews import leader_reviews
from trading.trial import select_agents_strategy


class LeaderContextTests(unittest.TestCase):
    def test_pullback_time_and_rounding(self):
        bids = [1000]*55 + [1050, 1100, 1080, 1040, 1045, 1060]
        ctx = price_context(bids, OPEN, OPEN+180*MIN, OPEN+210*MIN, 1062, 2, EXIT_WINDOW_SECONDS)
        self.assertEqual(ctx["bid_change_bps"], {"5": 95.24, "15": 600, "30": 600, "60": 600})
        self.assertEqual(ctx["minutes_since_15m_high"], 4)
        self.assertLess(ctx["trough_after_high_bps"], ctx["from_high_bps"])
        self.assertAlmostEqual(ctx["rebound_from_trough_bps"], 192.31)
        self.assertEqual(ctx["minutes_to_exit_window"], 15)
        self.assertEqual(ctx["minutes_to_close"], 30)
        for entry in (1000, 4999, 5000, 12345):
            ctx = price_context(bids, OPEN, OPEN+60*MIN, CLOSE, entry, 2, EXIT_WINDOW_SECONDS)
            bid = ctx["breakeven_bid_cents"]
            self.assertGreaterEqual(bid-ceil(bid*2/10000), entry)
            self.assertLess(bid-1-ceil((bid-1)*2/10000), entry)

    @patch("trading.agents.leader_context.alpaca.minute_bars")
    def test_no_future_or_incomplete_volume(self, read):
        ctx = dict(session_open=OPEN.isoformat())
        ev = {"A": dict(bid=1100, leader_context=ctx)}
        extra = [dict(t=(OPEN+i*MIN).isoformat(), v=50000, vw=500, c=500) for i in (-1, 15, 16)]
        read.return_value = {"A": bars()+extra}
        add_bars(ev, OPEN+15.75*MIN)
        read.assert_called_once_with(["A"], OPEN, OPEN+15*MIN)
        self.assertEqual(ctx["session_vwap_cents"], 1060)
        self.assertEqual(ctx["bid_vs_vwap_bps"], 377.36)
        self.assertEqual(ctx["recent_rvol"], 3)
        read.return_value = {"A": bars()[:-1]}
        add_bars(ev, OPEN+15.75*MIN)
        for name in ("recent_rvol", "session_vwap_cents", "bid_vs_vwap_bps"):
            self.assertIsNone(ctx[name])

    def test_selection_parity_and_no_io_on_scan(self):
        results = []
        for version in ("v9", "v9.1"):
            cfg = dict(DEFAULTS, agents_strategy=version)
            book = portfolio(cfg)
            nominations = []
            with patch("trading.market_data.alpaca.minute_bars") as read:
                for i in range(121):
                    shortlist = {}
                    scan(book, samples(i), OPEN+i*MIN, OPEN, CLOSE, cfg, mode="agents",
                         shortlist=shortlist)
                    if shortlist:
                        s, = shortlist
                        row = shortlist[s]
                        context = row.pop("leader_context", None)
                        nominations.append((i, s, row))
                        if version == "v9.1":
                            self.assertEqual(context["bid_change_bps"]["60"] is None, i == 59)
                        else:
                            self.assertIsNone(context)
                read.assert_not_called()
            self.assertEqual(len(nominations), 3)
            results.append(nominations)
        self.assertEqual(*results)

    @patch.object(Ollama, "generate")
    def test_prompt_isolation(self, generate):
        generate.return_value = {"A":dict(action="WAIT", score=30, priority=0, reason="test",
                                          news="unknown:0", research="No relevant headline")}
        row = dict(held=False, headlines=[], hour_gain_bps=80)
        Ollama().review({"A": row})
        self.assertTrue(generate.call_args.args[0].endswith(prompts.LEADERSHIP))
        Ollama().review({"A": dict(row, leader_context={})})
        self.assertEqual(generate.call_args.args[0], prompts.LEADER_CONTEXT)

    @patch("trading.market_data.alpaca.minute_bars")
    def test_journal_and_bar_failure(self, read):
        for failure in (False, True):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                db = connect(root)
                self.addCleanup(db.close)
                initialize(db, [(OPEN, CLOSE)], DEFAULTS)
                select_agents_strategy(db, "v9.1")
                co = Orchestrator({"agents": db}, Model())
                self.addCleanup(co.close)
                co.start_trial(root, DEFAULTS, [(OPEN, CLOSE)])
                read.side_effect = TimeoutError() if failure else None
                read.return_value = {"A": [dict(t=(OPEN+i*MIN).isoformat(), c=20, v=10, vw=20)
                                          for i in range(59)]}
                for i in range(61):
                    co.news = (OPEN+i*MIN, {})
                    process_quotes(co, OPEN+i*MIN, samples(i))
                    if i == 59:
                        co.pending["agents"][0].exception(timeout=3)
                self.assertEqual(select_agents_strategy(db, None), "v9.1")
                model, evidence = db.execute("SELECT model,evidence FROM assessments").fetchone()
                self.assertEqual(model, "fixture · paper-v9.1")
                self.assertIn("leader_context", json.loads(evidence)["A"])
                row, = leader_reviews(db, str(OPEN.date()))
                self.assertEqual(row["Next scan"], "REJECT" if failure else "BUY")
                self.assertEqual(row["RVOL"], None if failure else 1)
                self.assertEqual(row["Verdict"], "Unavailable" if failure else "BUY")
                self.assertEqual(db.execute("SELECT buys FROM days").fetchone()[0], int(not failure))
