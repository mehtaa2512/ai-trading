import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from trading.market_data import alpaca as feed
from trading.agents.risk import size
from trading.agents.technical import signals
from trading.config.settings import DEFAULTS
from trading.orchestration.pipeline import scan
from trading.portfolio.book import equity, portfolio
from trading.orchestration.session import tick
from trading.storage.journal import connect, initialize
from trading.storage.reports import report
from trading.storage.daily import daily_details

# Preserve historical $50 quote and penny-accurate P&L scenarios.
LARGE_BOOK = dict(DEFAULTS, capital=100_000, risk=50, daily_loss=100, allocation=1000,
                  positions=5, entries=10, stop=100, target=200)

SYMBOLS = """AAPL MSFT NVDA AMZN META GOOGL TSLA AMD INTC NFLX
AVGO QCOM CSCO ADBE AMAT MU TXN ORCL IBM CRM
JPM BAC WFC GS MS C V MA AXP SCHW
WMT COST HD LOW KO PEP MCD SBUX NKE DIS
XOM CVX CAT GE BA UNH JNJ PFE MRK ABBV""".split()

OPEN = datetime(2026, 12, 14, 9, 30, tzinfo=feed.NY)
MIN = timedelta(minutes=1)
CLOSE = OPEN + 390*MIN


def quote(at, price=50):
    return {"bp": price, "ap": price + .01, "bs": 2, "as": 3, "t": at.isoformat()}


def sample(book, i, price=50, paused=False):
    at = OPEN + i*MIN
    events = scan(book, {"AAPL": quote(at, price)}, at, OPEN, CLOSE, LARGE_BOOK, paused)
    return next(event for event in events if event[0] == "AAPL")


def entered():
    book = portfolio(LARGE_BOOK)
    for i in range(15):
        sample(book, i)
    assert sample(book, 15, 50.5)[1] == "BUY"
    return book


class EngineTest(unittest.TestCase):
    def test_signals(self):
        self.assertEqual(signals([100]*16), [])
        self.assertEqual(signals([100]*15+[101]),
                         ["15m breakout", "5m momentum", "5/15 SMA crossover"])
        self.assertEqual(signals([100]*15+[100.1])[:1], ["15m breakout"])

    def test_risk(self):
        book = portfolio(LARGE_BOOK)
        self.assertEqual(size(book, LARGE_BOOK, 10000, 9900, equity(book)), 1)
        self.assertEqual(size(book, LARGE_BOOK, 10000, 8000, equity(book)), 0)
        book["cash"] = 9999
        self.assertEqual(size(book, LARGE_BOOK, 10000, 9900, equity(book)), 0)

    def test_default_whole_share_limit(self):
        for price, action in [(49.90, "BUY"), (50, "REJECT")]:
            book = portfolio(DEFAULTS)
            self.assertEqual(equity(book), 20_000)
            for i in range(16):
                at = OPEN+i*MIN
                raw = {"AAPL": quote(at, price if i == 15 else 49)}
                result = scan(book, raw, at, OPEN, CLOSE, DEFAULTS)
            self.assertEqual(result[0][1], action)
            self.assertLessEqual(20_000-book["cash"], 5_000)

    def test_larger_whole_share_limit(self):
        book = portfolio(LARGE_BOOK)
        self.assertEqual(equity(book), 100_000)
        for i in range(15):
            sample(book, i, 99)
        self.assertEqual(sample(book, 15, 100)[1:3], ("REJECT", "insufficient budget"))
        self.assertEqual(book["cash"], 100_000)

    def test_gap_shutdown(self):
        book = entered()
        self.assertEqual(sample(book, 16, 40)[1:3], ("SELL", "daily loss"))
        self.assertEqual(sample(book, 17, 51.5)[1:3], ("REJECT", "daily loss"))
        self.assertLess(equity(book), 99000)

    def test_exits(self):
        self.assertEqual(sample(entered(), 16, 49.5)[2], "stop")
        self.assertEqual(sample(entered(), 16, 52)[2], "target")
        self.assertEqual(sample(entered(), 16, 50.5, True)[2], "emergency stop")
        self.assertEqual(sample(entered(), 375, 50.5)[2], "closing window")

    def test_stale(self):
        book = entered()
        results = scan(book, {"AAPL":quote(OPEN)}, OPEN+16*MIN, OPEN, CLOSE, LARGE_BOOK, True)
        self.assertEqual(results[0][1], "SKIP")
        self.assertIn("AAPL", book["holdings"])
        self.assertNotIn("AAPL", book["history"])

    @patch.dict("os.environ", APCA_API_KEY_ID="fake", APCA_API_SECRET_KEY="test")
    @patch("trading.market_data.alpaca.HTTPSConnection")
    def test_read_only(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"quotes":{}}'
        feed.quotes(SYMBOLS)
        request = connection.return_value.request.call_args
        self.assertEqual(request.args[0], "GET")
        self.assertIn("/v2/stocks/quotes/latest?", request.args[1])
        self.assertIn("feed=iex", request.args[1])
        self.assertEqual(request.kwargs["headers"]["APCA-API-KEY-ID"], "fake")
        response.status = 302
        with self.assertRaises(OSError):
            feed.quotes(SYMBOLS)


class JournalTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = connect(self.root)
        self.sessions = [(OPEN+timedelta(days=i), CLOSE+timedelta(days=i)) for i in range(5)]
        initialize(self.db, self.sessions, LARGE_BOOK)

    def tearDown(self):
        self.db.close()

    def test_restart(self):
        self.assertEqual(tick(self.db, OPEN-MIN), "waiting")
        for i in range(16):
            at = OPEN + i*MIN
            tick(self.db, at, {"AAPL":quote(at, 50.5 if i == 15 else 50)})
        self.db.close()
        self.db = connect(self.root)
        tick(self.db, at, {})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 16)
        tick(self.db, self.sessions[1][0], {"AAPL":quote(self.sessions[1][0])})
        self.assertEqual(self.db.execute("SELECT reason FROM decisions WHERE action='SELL'").fetchone()[0],
                         "overnight recovery")
        tick(self.db, self.sessions[-1][1])
        self.assertEqual([x[0] for x in self.db.execute("SELECT status FROM days")],
                         ["incomplete"]*2+["missed"]*3)

    def test_daily_mixed_results(self):
        for i in range(17):
            at = OPEN+i*MIN
            prices = (50, 50) if i < 15 else (50.5, 50.5) if i == 15 else (52, 49)
            tick(self.db, at, {"AAPL": quote(at, prices[0]), "MSFT": quote(at, prices[1])})
        stocks, trades = daily_details(self.db)[str(OPEN.date())]
        self.assertEqual([s["Stock"] for s in stocks], ["AAPL", "MSFT"])
        self.assertEqual([s["Day P&L ($)"] for s in stocks], [1.45, -1.54])
        self.assertEqual(sorted(t["Exit reason"] for t in trades), ["stop", "target"])
        self.assertEqual(self.db.execute("SELECT pnl_cents FROM days ORDER BY day").fetchone()[0], -9)

    def test_overnight_contribution(self):
        for i in range(16):
            at = OPEN+i*MIN
            tick(self.db, at, {"AAPL": quote(at, 50.5 if i == 15 else 50)})
        second = self.sessions[1][0]
        tick(self.db, second, {})
        third = self.sessions[2][0]
        tick(self.db, third, {"AAPL": quote(third, 51)})
        reports = daily_details(self.db)
        self.assertEqual(reports[str(OPEN.date())][0][0]["Day P&L ($)"], -0.03)
        self.assertEqual(reports[str(second.date())][0][0]["Day P&L ($)"], 0)
        stock, trades = reports[str(third.date())]
        self.assertEqual(stock[0]["Day P&L ($)"], 0.48)
        self.assertEqual(trades[0]["Realized ($)"], 0.45)
        for day, pnl in self.db.execute("SELECT day,pnl_cents FROM days WHERE scans>0"):
            self.assertEqual(reports[day][0][0]["Day P&L ($)"], pnl/100)

    def test_five_sessions(self):
        for start,end in self.sessions:
            for i in range(390):
                at = start+i*MIN
                price = 50 if i < 15 else 50.5 if i == 15 else 52
                q = quote(at, price)
                tick(self.db, at, dict.fromkeys(SYMBOLS, q))
            tick(self.db, end)
        self.assertEqual(tick(self.db,end), "done")
        report(self.db,self.root)
        self.assertTrue((self.root / str(OPEN.date()) / "stocks.csv").exists())
        self.assertTrue((self.root / str(OPEN.date()) / "trades.csv").exists())
        self.assertEqual(len((self.root/"daily.csv").read_text().splitlines()),6)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0],97500)
        for status, buys, sells, pnl in self.db.execute("SELECT status,buys,sells,pnl_cents FROM days"):
            self.assertEqual((status,buys,sells), ("finished",10,10))
            self.assertGreater(pnl,0)
        book = json.loads(self.db.execute("SELECT book FROM trial").fetchone()[0])
        self.assertEqual(book["cash"], LARGE_BOOK["capital"] +
                         self.db.execute("SELECT SUM(pnl_cents) FROM days").fetchone()[0])

    def test_dashboard(self):
        from streamlit.testing.v1 import AppTest
        for i in range(16):
            at = OPEN+i*MIN
            tick(self.db, at, {"AAPL": quote(at, 50.5 if i == 15 else 50)})
        with patch("trading.config.settings.ROOT", self.root):
            app = AppTest.from_file("../dashboard.py").run(timeout=60)
            self.assertFalse(app.exception)
            self.assertEqual(app.metric[3].value, "1")
            self.assertEqual(app.selectbox[0].value, str(OPEN.date()))
            self.assertEqual(app.dataframe[0].value.iloc[0]["Stock"], "AAPL")
            self.assertEqual(len(app.get("download_button")), 4)
            self.assertEqual(app.dataframe[2].value.iloc[0]["Open"], 1)
            self.assertEqual(app.dataframe[4].value.iloc[0]["All three"], "Pending")
            app.selectbox[0].select(str(self.sessions[1][0].date())).run()
            self.assertFalse(app.exception)
            self.assertFalse(app.get("download_button"))
