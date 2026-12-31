import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.shadow import evaluate, stock_metrics
from trading.config.settings import DEFAULTS
from trading.market_data import alpaca
from trading.orchestration.shadow import ShadowMonitor
from trading.storage.journal import connect, initialize
from trading.storage.shadow import comparison


def bars(start, v=10):
    return [dict(t=(start+i*MIN).isoformat(), vw=10+i, o=10, c=11, v=v)
            for i in range(16)]


class ShadowTests(unittest.TestCase):
    def test_same_time_volume_weighting_and_cutoff(self):
        previous = [OPEN-timedelta(days=i) for i in range(3, 8)]
        rows = bars(OPEN, 15)
        rows[0]["v"] = 30
        rows[15]["v"] = 999999
        rows += [b for a in previous for b in bars(a)]
        result = stock_metrics(rows, OPEN, OPEN+15*MIN, previous)
        self.assertAlmostEqual(result["rvol"], 1.6)
        self.assertAlmostEqual(result["vwap"], (17*15+10)/16)
        partial = stock_metrics(rows, OPEN, OPEN+15*MIN, previous[:4])
        self.assertEqual(partial, {"vwap":result["vwap"]})
        self.assertEqual(stock_metrics(bars(OPEN), OPEN, OPEN+25*MIN, previous), {})

    @patch.object(alpaca, "calendar", side_effect=TimeoutError)
    @patch.object(alpaca, "minute_bars")
    def test_independent_inputs(self, read, calendar):
        spy = bars(OPEN)
        spy[14]["c"] = 9
        read.side_effect = [{"SPY": spy, "QQQ": bars(OPEN)}, {"ABC":bars(OPEN)}, TimeoutError()]
        metrics = evaluate(OPEN, OPEN+15*MIN, ["ABC","XYZ"])
        self.assertLess(metrics["ABC"]["SPY"], 0)
        self.assertGreater(metrics["XYZ"]["QQQ"], 0)
        self.assertEqual(metrics["ABC"]["vwap"], 17)
        self.assertNotIn("rvol", metrics["ABC"])
        self.assertNotIn("vwap", metrics["XYZ"])

    @patch.object(alpaca, "read")
    def test_pages(self, read):
        read.side_effect = [dict(bars={"ABC":[1]}, next_page_token="page2"), dict(bars={"ABC":[2]})]
        self.assertEqual(alpaca.minute_bars(["ABC"], OPEN, OPEN+MIN), {"ABC":[1,2]})
        self.assertEqual(read.call_args.kwargs["page_token"], "page2")

    @patch("trading.orchestration.shadow.evaluate")
    def test_shared_results_repeated_entries_and_failure(self, fetch):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        dbs = {m:connect(Path(folder.name)/m) for m in ("rules","review")}
        for db in dbs.values():
            self.addCleanup(db.close)
            initialize(db, [(OPEN,CLOSE)], DEFAULTS)
            for i, action, pnl in [(15,"BUY",0),(16,"SELL",-125),(20,"BUY",0),(21,"SELL",50)]:
                at = OPEN+i*MIN
                db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",
                           (at.isoformat(),"ABC",action,"","",1,5002,pnl,json.dumps(quote(at))))
            db.commit()
        fetch.side_effect = lambda a, t, s: ({"ABC":dict(rvol=1.5,vwap=50.01,SPY=1,QQQ=1)}
                                             if t == OPEN+15*MIN else {})
        monitor = ShadowMonitor(dbs)
        self.addCleanup(monitor.close)
        monitor.update()
        for job, _ in monitor.pending.values():
            job.result(timeout=3)
        monitor.update()
        self.assertEqual(fetch.call_count, 2)
        for db in dbs.values():
            summary, rows = comparison(db, str(OPEN.date()))
            self.assertEqual(rows[0]["Volume"], "Keep")
            self.assertEqual(rows[0]["Above VWAP"], "Skip")
            self.assertEqual(rows[1]["All three"], "Unknown")
            self.assertEqual(summary[-1]["P&L change ($)"], 1.25)
            self.assertEqual(summary[-1]["Unscored"], 1)
