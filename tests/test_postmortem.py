import csv
import json
import tempfile
import unittest
from pathlib import Path

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.config.settings import DEFAULTS
from trading.storage.journal import connect, initialize
from trading.storage.postmortem import signal_outcomes, summary
from trading.storage.reports import report


class PostmortemTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = connect(self.root)
        self.addCleanup(self.db.close)
        self.day = str(OPEN.date())
        initialize(self.db, [(OPEN, CLOSE)], DEFAULTS)

    def record(self, minute, action, price, reason="", fill=0, pnl=0, stale=False):
        at = OPEN + minute*MIN
        raw = quote(at-MIN if stale else at, price)
        self.db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",
                        (at.isoformat(), "ABC", action, reason, "breakout", 1, fill, pnl, json.dumps(raw)))

    def finish(self):
        self.db.execute("UPDATE days SET status='incomplete',scans=6")
        self.db.commit()

    def test_fill_exit_reentry_and_fixed_windows(self):
        self.record(0, "BUY", 10, fill=1002)
        self.record(2, "SELL", 9.91, "stop", 990, -12)
        self.record(5, "BUY", 10.1, fill=1012)
        self.record(10, "SELL", 10.2, "target", 1019, 7)
        self.record(15, "WAIT", 10.03)
        self.record(30, "WAIT", 9.9)
        self.assertEqual(signal_outcomes(self.db, self.day), [])
        self.finish()
        self.db.execute("PRAGMA query_only=ON")
        rows = signal_outcomes(self.db, self.day)
        self.assertEqual([r["Outcome"] for r in rows[:3]], ["Positive entry", "Flat", "Negative entry"])
        self.assertEqual([r["Realized USD"] for r in rows], [-.12]*3 + [.07]*3)
        self.assertEqual(rows[0]["Sell cents"], 1009)
        self.assertEqual(rows[0]["Exit reason"], "stop")

    def test_reject_coverage_and_export(self):
        self.record(0, "REJECT", 10, "WAIT 42: uncertain")
        self.record(5, "WAIT", 11, stale=True)
        self.record(15, "WAIT", 11)
        self.record(30, "WAIT", 9)
        self.record(389, "REJECT", 10, "weak watchlist")
        self.record(394, "WAIT", 11)
        self.finish()
        rows = signal_outcomes(self.db, self.day)
        self.assertEqual(rows[0]["Group"], "Review WAIT")
        self.assertEqual([r["Outcome"] for r in rows],
                         ["Missing quote", "Missed rise", "Avoided decline"] + ["Outside session"]*3)
        self.assertIsNone(summary(rows)[0]["Mean return %"])
        self.assertEqual(summary(rows)[1]["Up"], 1)
        report(self.db, self.root)
        report(self.db, self.root)
        for name, count in (("postmortem", 6), ("postmortem_summary", 6), ("rejections", 2)):
            with (self.root/self.day/f"{name}.csv").open() as f:
                self.assertEqual(len(list(csv.DictReader(f))), count)
