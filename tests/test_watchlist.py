import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from tests.test_trial import OPEN, CLOSE, MIN, quote, SYMBOLS
from trading.agents.universe import select, universe
from trading.config.settings import DEFAULTS, MODES
from trading.orchestration.coordinator import Orchestrator
from trading.orchestration.session import process_quotes
from trading.orchestration.watchlist import DailyWatchlist
from trading.storage.journal import connect, initialize
from trading.storage.watchlists import load, save


def snapshot(price=50, volume=100000):
    yesterday = OPEN - timedelta(days=3)
    return dict(latestQuote=quote(OPEN, price),
                dailyBar=dict(t=OPEN.isoformat(), v=500),
                prevDailyBar=dict(t=yesterday.isoformat(), c=price, v=volume))


class WatchlistTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_asset_filter(self):
        stock = dict(symbol="ANY", tradable=True, status="active", exchange="NYSE",
                     name="Any Common Stock", **{"class": "us_equity"})
        others = [dict(stock, symbol="BAD", **change) for change in
                  (dict(exchange="OTC"), dict(tradable=False), dict(name="Fund Common Stock"),
                   dict(status="inactive"), dict(name="Any Warrant"))]
        self.assertEqual(universe(others+[stock]), ["ANY"])

    def test_eligibility_and_ranking(self):
        data = {s: snapshot() for s in SYMBOLS}
        data["NEW"] = snapshot()
        data["STALE"] = dict(snapshot(), latestQuote=quote(OPEN-MIN, 50))
        data["WIDE"] = dict(snapshot(), latestQuote=dict(quote(OPEN, 50), ap=51))
        data["PENNY"] = snapshot(1)
        data["COSTLY"] = snapshot(100)
        data["THIN"] = snapshot(volume=5)
        data["GAP"] = dict(snapshot(), latestQuote=quote(OPEN, 70))
        result = select(data, OPEN, OPEN, DEFAULTS, {"NEW"})
        self.assertEqual(result["eligible"], 51)
        self.assertEqual(len(result["stocks"]), 50)
        self.assertEqual(result["stocks"][0]["symbol"], "NEW")

    def test_premarket_fallback(self):
        snap = snapshot()
        snap["dailyBar"] = snap["prevDailyBar"]
        at = OPEN - 10*MIN
        pre = dict(snap, latestTrade=dict(t=at.isoformat(), p=52))
        rows = select({"ABC": snap, "XYZ": pre}, at, OPEN, DEFAULTS)["stocks"]
        self.assertEqual([r["source"] for r in rows], ["Premarket trade", "Prior close"])

    @patch("trading.orchestration.watchlist.discover")
    def test_confirm_restart_and_failure(self, discover):
        pre = select({"OLD": snapshot()}, OPEN-MIN, OPEN, DEFAULTS)
        final = select({"NEW": snapshot()}, OPEN, OPEN, DEFAULTS)
        save(self.root, pre)
        discover.side_effect = [TimeoutError(), final]
        watch = DailyWatchlist(self.root, DEFAULTS)
        self.addCleanup(watch.close)
        self.assertEqual(watch.update(OPEN-MIN, OPEN), ("OLD",))
        self.assertEqual(watch.update(OPEN, OPEN), ())
        with self.assertRaises(TimeoutError):
            watch.pending.result(timeout=3)
        self.assertEqual(watch.update(OPEN, OPEN), ())
        self.assertIn("failed", watch.error)
        watch.update(OPEN+MIN, OPEN)
        watch.pending.result(timeout=3)
        self.assertEqual(watch.update(OPEN+MIN, OPEN), ("NEW",))
        restarted = DailyWatchlist(self.root, DEFAULTS)
        self.addCleanup(restarted.close)
        self.assertEqual(restarted.update(OPEN+10*MIN, OPEN), ("NEW",))
        self.assertEqual(discover.call_count, 2)
        self.assertIsNone(load(self.root, "2026-12-15", "confirmed"))

    def test_shared_selection_and_carried_exit(self):
        dbs = {mode: connect(self.root/mode) for mode in MODES}
        for db in dbs.values():
            self.addCleanup(db.close)
            initialize(db, [(OPEN, CLOSE)], DEFAULTS)
        db = dbs["rules"]
        book = json.loads(db.execute("SELECT book FROM trial").fetchone()[0])
        book["holdings"]["OLD"] = dict(qty=1, mark=5000, entry=5000, date="2026-12-11",
                                       strategy="test", stop=4900, target=5200)
        book["cash"] -= 5000
        with db:
            db.execute("UPDATE trial SET book=?", (json.dumps(book),))
        co = Orchestrator(dbs, None)
        self.addCleanup(co.close)
        raw = dict(OLD=quote(OPEN, 51), NEW=quote(OPEN, 55), EXTRA=quote(OPEN, 12))
        process_quotes(co, OPEN, raw, selected=("NEW","MISSING"))
        for mode, db in dbs.items():
            decisions = dict(db.execute("SELECT symbol,action FROM decisions"))
            self.assertEqual(decisions.pop("OLD", None), "SELL" if mode == "rules" else None)
            self.assertEqual(decisions, {"NEW":"WAIT", "MISSING":"SKIP"})
