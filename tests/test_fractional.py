import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from tests.test_trial import OPEN, CLOSE, MIN, quote
from tests.test_watchlist import snapshot
from trading.agents.universe import select
from trading.config.settings import DEFAULTS
from trading.orchestration.session import tick
from trading.portfolio.quantity import amount, quantity
from trading.storage.daily import csv_text, daily_details
from trading.storage.journal import connect, initialize


class FractionalTests(unittest.TestCase):
    def test_watchlist_and_minimum(self):
        data = {"YES":snapshot(200), "NO":snapshot(200), "CHEAP":snapshot(10)}
        result = select(data, OPEN, OPEN, DEFAULTS, fractionable={"YES"})
        flags = {s["symbol"]:s["fractionable"] for s in result["stocks"]}
        self.assertEqual(flags, {"YES": True, "CHEAP": False})
        self.assertEqual(quantity(20000, 99, True), 0)
        self.assertEqual(quantity(20000, 100, True), 0.005)
        self.assertEqual(quantity(20000, 2000, False), 0)
        self.assertEqual(quantity(20000, 2000, True, 2000, 100), 0.05)
        self.assertEqual(amount(101, 0.5), 51)

    def test_expensive_stock_restart_and_overnight_reconciliation(self):
        with tempfile.TemporaryDirectory() as root:
            day = timedelta(days=1)
            db = connect(Path(root))
            initialize(db, [(OPEN, CLOSE), (OPEN+day, CLOSE+day)], DEFAULTS)
            for i in range(16):
                at = OPEN+i*MIN
                tick(db, at, {s:quote(at, 200 if i == 15 else 198) for s in ("YES","NO")},
                     fractionable={"YES"})
            db.close()
            db = connect(Path(root))
            self.addCleanup(db.close)
            book = json.loads(db.execute("SELECT book FROM trial").fetchone()[0])
            self.assertEqual(list(book["holdings"]), ["YES"])
            qty = book["holdings"]["YES"]["qty"]
            self.assertEqual(qty, 0.249925)
            self.assertEqual(book["cash"], 15000)
            self.assertEqual(db.execute("SELECT shares FROM decisions WHERE action='BUY'").fetchone()[0], qty)
            tick(db, CLOSE)
            tick(db, OPEN+day, {"YES": quote(OPEN+day, 210)})
            balance = json.loads(db.execute("SELECT book FROM trial").fetchone()[0])
            self.assertEqual(balance["holdings"], {})
            self.assertEqual(balance["cash"], 20247)
            details = daily_details(db)
            for date,pnl in db.execute("SELECT day,pnl_cents FROM days"):
                stocks, trades = details[date]
                self.assertEqual(stocks[0]["Day P&L ($)"], pnl/100)
                self.assertIn("0.249925", csv_text(trades))
            self.assertEqual(db.execute("SELECT sum(pnl_cents) FROM days").fetchone()[0], 247)
