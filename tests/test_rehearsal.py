"""Accelerated worker rehearsal. No live credentials, requests or trial files."""
import csv
import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import wait
from datetime import datetime, timedelta
from itertools import islice, product
from pathlib import Path
from string import ascii_uppercase
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_trial import MIN, quote
from trading import trial
from trading.config import settings
from trading.market_data import fundamentals
from trading.models.ollama import DAILY_FIELDS
from trading.storage.journal import connect, initialize
from trading.storage.tool_usage import usage
from trading.storage.shadow import comparison
from trading.storage.learning import connect_memory, lessons

OPEN = datetime(2027, 1, 4, 9, 30, tzinfo=trial.feed.NY)
DAY = timedelta(days=1)


class ScriptedModel:
    name = "rehearsal"

    def plan(self, evidence, definitions):
        return [{"function": {"name": "get_earnings_calendar",
                              "arguments": {"symbol": next(iter(evidence))}}}]

    def review(self, evidence, **kwargs):
        rows = []
        for symbol, obs in evidence.items():
            row = dict(symbol=symbol, action="HOLD" if obs["held"] else "BUY",
                       score=80, reason="fixture")
            if "headlines" in obs:
                row.update(priority=4, sentiment="unknown", citation=0, research="fixture")
            rows.append(row)
        return {"reviews": rows}

    def propose_experiment(self, prompt, schema, evidence):
        return dict(rule="observe", rationale="Rehearsal", limitation="Synthetic quotes")

    def evaluate_day(self, facts):
        return dict.fromkeys(DAILY_FIELDS, "fixture")


class Restart(Exception):
    pass


class Rehearsal(unittest.TestCase):
    def test_worker(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        sessions = [(a, a+390*MIN) for a in (OPEN, OPEN+DAY)]
        db = connect(root)
        initialize(db, sessions, settings.DEFAULTS)
        db.close()
        symbols = ["".join(s) for s in islice(product(ascii_uppercase, repeat=3), 3285)]
        assets = [dict(symbol=s, tradable=True, fractionable=True, status="active", exchange="NYSE",
                       name="Example Common Stock", **{"class": "us_equity"}) for s in symbols]
        at = OPEN-90*MIN
        restarted = False
        model = ScriptedModel()
        heartbeat = trial.heartbeat

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return at

        def snapshots(batch):
            previous = at - (4 if at.date() == OPEN.date() else 1)*DAY
            bar = dict(t=previous.isoformat(), c=10, v=100000)
            return {s: dict(latestQuote=quote(at, 10), prevDailyBar=bar, dailyBar=bar) for s in batch}

        def quotes(selected):
            minute = int((at-OPEN).total_seconds()//60) % 1440
            if at.date() != OPEN.date() and minute == 100:
                raise TimeoutError()
            price = 10 if minute < 15 else 10.1 if minute < 40 else 10.5
            if minute >= 340:
                price = 10.7
            return {s: quote(at, price) for s in selected}

        def plan(evidence, definitions):
            if at.date() != OPEN.date() and at < OPEN+DAY+22*MIN:
                raise TimeoutError()
            return ScriptedModel().plan(evidence, definitions)

        model.plan = plan

        def calendar(day):
            if day != OPEN.date() and at < OPEN+DAY+342*MIN:
                raise OSError("fixture")
            return {}

        def indicators(opening, cutoff, stocks):
            return {s: dict(rvol=2, vwap=9, SPY=1, QQQ=1) for s in stocks}

        def synchronize(coordinator, state, watchlist):
            heartbeat(coordinator, state, watchlist)
            futures = [item[0] for item in (*coordinator.pending.values(),
                                             *coordinator.after_close.values())]
            if coordinator.learning_job:
                futures.append(coordinator.learning_job)
            if watchlist.pending:
                futures.append(watchlist.pending)
            self.assertFalse(wait(futures, timeout=5).not_done)

        def advance(seconds):
            nonlocal at, restarted
            if seconds == 2:
                at += timedelta(seconds=2)
            else:
                at = at.replace(second=0)+MIN
            if at == OPEN+391*MIN:
                at = OPEN+DAY-90*MIN
            if at == OPEN+DAY+35*MIN and not restarted:
                restarted = True
                raise Restart()
            self.assertLess(at, OPEN+DAY+395*MIN)

        with patch.object(settings, "ROOT", root), patch.multiple(
                trial, ROOT=root, connect=lambda path=root: connect(path), now=lambda: at,
                time=SimpleNamespace(sleep=advance, time=lambda: 0), heartbeat=synchronize,
                configured_model=lambda: model, load_paper_keys=lambda: None), patch.multiple(
                trial.feed, assets=lambda: assets, snapshots=snapshots, quotes=quotes,
                minute_bars=lambda names, start, end: {
                    s: [dict(t=(end-i*MIN).isoformat(), c=10, v=300 if s == symbols[50] and i <= 5 else 100,
                             vw=10) for i in range(1, 16)]
                    for s in names}, news=lambda *args: []), patch("trading.agents.universe.datetime", Clock), \
                patch("trading.orchestration.shadow.evaluate", indicators), \
                patch.object(fundamentals, "calendar", calendar), \
                patch.dict(os.environ, TRADING_FMP="1", FMP_API_KEY="fixture", TRADING_OPENAI_REVIEW="0"), \
                patch.object(sys, "argv", ["trial", "run"]):
            with self.assertRaises(Restart):
                trial.run()
            trial.run()
            memory = connect_memory(root/"agents"/"learning.sqlite")
            self.addCleanup(memory.close)
            records = lessons(memory)
            self.assertEqual([r["day"] for r in records], ["2027-01-04", "2027-01-05"])
            for row in records:
                self.assertEqual(row["error"], "")
                self.assertEqual(row["proposal"]["rule"], "observe")
                self.assertEqual(row["attempts"], 1)
            for mode in settings.MODES:
                path = settings.directory(mode)
                db = connect(path)
                self.addCleanup(db.close)
                sessions = db.execute("SELECT day,status,scans,buys,sells,open_positions,"
                                      "pnl_cents,equity_cents FROM days ORDER BY day").fetchall()
                self.assertGreater(db.execute("SELECT COUNT(*) FROM decisions WHERE action='BUY' "
                                              "AND shares != CAST(shares AS INTEGER)").fetchone()[0], 0)
                balance = settings.DEFAULTS["capital"]
                for i, (day,status,scans,buys,sells,held,pnl,equity) in enumerate(sessions):
                    self.assertEqual((status, scans), (("finished",390),("incomplete",389))[i])
                    self.assertGreater(buys, 0)
                    self.assertEqual((sells, held), (buys, 0))
                    summary, entries = comparison(db, day)
                    self.assertEqual(len(entries), buys)
                    self.assertTrue(all(r["All three"] == "Keep" for r in entries))
                    self.assertEqual(summary[-1]["Closed"], sells)
                    balance += pnl
                    self.assertEqual(balance, equity)
                    if mode == "rules":
                        self.assertTrue((path/day/"python_comparison.csv").stat().st_size)
                        with (path/day/"watchlist_rotation.csv").open() as file:
                            rotations = list(csv.DictReader(file))
                        self.assertGreaterEqual(len(rotations), 24)
                        self.assertEqual(rotations[1]["Added"], symbols[50])
                        self.assertEqual(rotations[1]["Recent RVOL"], "125")
                    for kind in ("stocks", "trades", "strategies"):
                        self.assertTrue((path/day/f"{kind}.csv").stat().st_size)
                self.assertEqual(db.execute("SELECT count(*) FROM assessments WHERE agent='daily' "
                                            "AND error=''").fetchone()[0], 2)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(json.loads(db.execute("SELECT book FROM trial").fetchone()[0])["cash"], balance)
                print(mode, sessions)
                if mode == "agents":
                    report = usage(db)
                    self.assertEqual(report["failed"], 3)
                    self.assertTrue(any(r["status"] == "unavailable" for r in report["calls"]))
                    self.assertTrue(any(r["closed"] for r in report["calls"]))
