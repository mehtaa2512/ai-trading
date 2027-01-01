import tempfile
import unittest
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from tests.test_trial import OPEN, CLOSE, MIN, SYMBOLS, quote
from tests.test_watchlist import snapshot
from trading.agents.universe import discover, intraday, select
from trading.config.settings import DEFAULTS
from trading.orchestration.coordinator import Orchestrator
from trading.orchestration.pipeline import scan
from trading.orchestration.watchlist import DailyWatchlist, activate
from trading.portfolio.book import portfolio
from trading.storage.strategy_comparison import compare
from trading.storage.watchlists import load, revisions, rotation, save


def bars():
    return [dict(t=(OPEN+i*MIN).isoformat(), v=300 if i >= 10 else 100,
                 c=10+i/100, vw=10 if i < 10 else 11) for i in range(15)]


def screen(minute, names):
    return dict(day=str(OPEN.date()), stage="confirmed", as_of=(OPEN+minute*MIN).isoformat(),
                eligible=len(names), stocks=[dict(symbol=s, fractionable=True) for s in names])


class IntradayTests(unittest.TestCase):
    def test_completed_bars_only(self):
        rows = bars()
        cutoff = OPEN+15*MIN
        extra = [dict(rows[0], t=(OPEN+i*MIN).isoformat(), v=999999, vw=900) for i in (-1, 15, 16)]
        self.assertEqual(intraday(rows+extra, OPEN, cutoff, 11),
                         dict(recent_rvol=3, vwap=10.6, above_vwap=True, move="breakout"))
        self.assertEqual(intraday(rows, OPEN, cutoff-MIN, 11), {})
        self.assertEqual(intraday(rows[:-1], OPEN, cutoff, 11), {})
        rows[9]["c"], rows[-1]["c"] = 9.8, 10
        result = intraday(rows, OPEN-30*MIN, cutoff, 11)
        self.assertEqual(result, dict(recent_rvol=3, move="recovery"))
        self.assertNotIn("recent_rvol", intraday(rows[1:], OPEN, cutoff, 11))

    def test_discovery_news_and_bounded_bars(self):
        at = OPEN+15*MIN
        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return at

        data = {str(i): dict(snapshot(), latestQuote=quote(at, 10)) for i in range(200)}
        data["99"]["minuteBar"] = bars()[-1]
        articles = [dict(symbols=[s], created_at=(at+offset*MIN).isoformat())
                    for s, offset in [("99", -1), ("1", 1), ("2", -1441)]]
        assets = [dict(symbol=s) for s in data]
        with patch("trading.agents.universe.datetime", Clock), \
                patch("trading.agents.universe.universe", return_value=list(data)), \
                patch.multiple("trading.agents.universe.alpaca", assets=lambda: assets,
                               snapshots=lambda batch: data, news=lambda at: articles), \
                patch("trading.agents.universe.alpaca.minute_bars",
                      side_effect=lambda names, start, end: {s: bars() if s == "99" else [] for s in names}) as read:
            result = discover(OPEN, DEFAULTS, True)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(len(read.call_args.args[0]), 125)
        self.assertEqual(read.call_args.args[1:], (OPEN, at))
        winner = result["stocks"][0]
        self.assertEqual(winner["symbol"], "99")
        self.assertEqual(winner["news_at"], (at-MIN).isoformat())
        self.assertIn("unusual volume", winner["reason"])
        self.assertEqual(sum(r["recent_news"] for r in result["stocks"]), 1)
        self.assertEqual(result["vwap_coverage"], 1)
        early = select({"A": snapshot()}, OPEN, OPEN, DEFAULTS)["stocks"][0]
        self.assertIsNone(early["recent_rvol"])
        self.assertIsNone(early["recent_news"])

    def test_rotation_restart_failure_and_expiry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            initial = activate(screen(0, SYMBOLS), None, OPEN, OPEN)
            save(root, initial)
            new = ["NEW"+str(i) for i in range(10)]
            watch = DailyWatchlist(root, DEFAULTS)
            self.addCleanup(watch.close)
            with patch("trading.orchestration.watchlist.discover",
                       return_value=screen(15, new+SYMBOLS[::-1])):
                self.assertEqual(watch.update(OPEN+15*MIN, OPEN), tuple(SYMBOLS))
                watch.pending.result(timeout=3)
                names = watch.update(OPEN+16*MIN, OPEN)
            self.assertEqual(len(names), 50)
            self.assertEqual(set(names)-set(SYMBOLS), set(new[:5]))
            self.assertTrue(set(SYMBOLS[:25]) <= set(names))
            saved = load(root, str(OPEN.date()), "confirmed")
            self.assertEqual(len(revisions(saved)), 2)
            self.assertEqual(list(rotation(saved))[-1]["Active ET"], (OPEN+16*MIN).isoformat()[:19])
            later = activate(screen(30, SYMBOLS+new), saved, OPEN+31*MIN, OPEN)
            self.assertTrue(set(new[:5]) <= {r["symbol"] for r in later["stocks"]})
            restarted = DailyWatchlist(root, DEFAULTS)
            self.addCleanup(restarted.close)
            self.assertEqual(restarted.update(OPEN+20*MIN, OPEN), names)
            for value in (TimeoutError(), screen(21, SYMBOLS), screen(40, SYMBOLS),
                          dict(screen(30, SYMBOLS), day="2026-12-11")):
                restarted.pending_key = restarted.key
                restarted.pending = Future()
                if isinstance(value, Exception):
                    restarted.pending.set_exception(value)
                else:
                    restarted.pending.set_result(value)
                self.assertEqual(restarted.update(OPEN+30*MIN, OPEN), names)
                self.assertTrue(restarted.error)
                self.assertEqual(load(root, str(OPEN.date()), "confirmed"), saved)

    def test_contiguous_samples_and_held_stop(self):
        cfg = dict(DEFAULTS, rules_strategy="leadership-v1")
        book = portfolio(cfg)
        for i in range(18):
            at = OPEN+i*MIN
            raw = {s: quote(at, 10) for s in ("AC" if i == 16 else "ABC")}
            if i == 16:
                book["holdings"]["D"] = dict(qty=1, mark=1000, entry=1000,
                    date=str(at.date()), strategy="test", stop=980, target=1040)
                raw["D"] = quote(at, 9.7)
            events = scan(book, raw, at, OPEN, CLOSE, cfg)
            if i == 16:
                self.assertIn(("D", "SELL", "stop"), [event[:3] for event in events])
        self.assertEqual(len(book["history"]["A"]), 16)
        self.assertEqual(len(book["leadership"]["history"]["A"]), 18)
        for state in (book, book["leadership"]):
            self.assertEqual(len(state["history"]["B"]), 1)

    def test_replay_activation_fractions_and_held_quotes(self):
        first = screen(0, ["A"])
        last = dict(screen(14, ["B"]), activated_at=(OPEN+16*MIN).isoformat(), previous=[first])
        last["stocks"][0]["fractionable"] = False
        samples = [(OPEN+i*MIN, {"A": quote(OPEN+i*MIN, 90 if i == 16 else 100+i/10),
                                 "B": quote(OPEN+i*MIN, 100+i/10)}) for i in range(34)]
        results, fills = compare(samples, OPEN, CLOSE, DEFAULTS, (), screen=last)
        self.assertEqual([(r["Stock"], r["Action"]) for r in fills], [("A", "BUY"), ("A", "SELL")]*2)
        self.assertEqual(fills[1]["Reason"], "stop")
        self.assertEqual(fills[0]["Time ET"], (OPEN+15*MIN).isoformat())
        self.assertFalse(any(row["Unrecorded quotes"] for row in results))
        samples[16][1].pop("A")
        rows, _ = compare(samples, OPEN, CLOSE, DEFAULTS, (), screen=last)
        self.assertEqual(rows[0]["Unrecorded quotes"], 1)

    def test_order_only_change_keeps_research(self):
        co = Orchestrator({}, None)
        self.addCleanup(co.close)
        co.symbols = ("A", "B")
        co.news = (OPEN, {})
        co.last["research"] = OPEN
        co.research_cycle(OPEN+MIN, ("B", "A"))
        self.assertEqual(co.news, (OPEN, {}))
        self.assertFalse(co.pending)
