import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.learning import evidence, propose, validate
from trading.config.settings import DEFAULTS
from trading.learn import observe
from trading.storage.journal import connect, initialize, log
from trading.storage.learning import connect_memory, lessons, remember, review


class LearningTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.memory = connect_memory(self.root / "learning.sqlite")
        self.addCleanup(self.memory.close)
        self.db = connect(self.root)
        self.addCleanup(self.db.close)
        initialize(self.db, [(OPEN, CLOSE)], DEFAULTS)
        self.day = str(OPEN.date())
        self.model = Mock()
        self.model.name = "local"
        self.proposal = dict(rule="first_only", rationale="Check repeat losses", limitation="Small sample")
        self.model.propose_experiment.return_value = self.proposal

    def populate(self):
        for i, action, px, pnl in [(20, "BUY", 1002, 0), (25, "SELL", 1010, 8),
                                   (40, "BUY", 1030, 0), (44, "SELL", 1000, -30)]:
            at = OPEN+i*MIN
            self.db.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",
                            (at.isoformat(), "ABC", action, "private text", "15m breakout" if i == 20
                             else "5m momentum", 1, px, pnl, json.dumps(quote(at, px/100))))
        self.db.execute("UPDATE days SET scans=4,status='incomplete',pnl_cents=-22")
        log(self.db, OPEN, "agents", "local", {}, {})

    def test_isolated_history_and_duplicate_import(self):
        self.populate()
        original = self.db.execute("SELECT book FROM trial").fetchone()
        for _ in range(2):
            observe(self.memory, self.root/"journal.sqlite", self.model, "replay")
        self.model.propose_experiment.assert_called_once()
        self.assertNotIn("private text", str(self.model.propose_experiment.call_args))
        record, = lessons(self.memory)
        self.assertFalse(record["facts"]["comparable"])
        self.assertEqual(record["facts"]["screens"]["first_only"]["net"], 8)
        self.assertEqual(record["facts"]["screens"]["delay_open"]["net"], -30)
        self.assertEqual(record["facts"]["screens"]["breakout"]["net"], 8)
        self.assertEqual(record["validation"]["state"], "collecting")
        self.assertEqual(self.db.execute("SELECT book FROM trial").fetchone(), original)
        with self.assertRaises(ValueError):
            review(self.memory, self.day, "approve")
        review(self.memory, self.day, "reject")
        with self.assertRaises(ValueError):
            review(self.memory, self.day, "reject")

    def test_bad_output_retries_are_bounded(self):
        self.populate()
        self.model.propose_experiment.return_value = dict(self.proposal, rule="send_order")
        for _ in range(4):
            observe(self.memory, self.root/"journal.sqlite", self.model, "trial")
        self.assertEqual(self.model.propose_experiment.call_count, 3)
        row, = lessons(self.memory)
        self.assertEqual((row["error"],row["proposal"]), ("ValueError", {}))

    def test_no_trades_no_inference(self):
        self.db.execute("UPDATE days SET scans=4,status='incomplete',pnl_cents=0")
        facts = evidence(self.db, self.day)
        self.assertEqual(propose(self.model, facts, [])["rule"], "observe")
        self.model.propose_experiment.assert_not_called()

    def test_approval_requires_later_complete_matched_trial_sessions(self):
        def add(day, source="trial", setup="v7", complete=True):
            facts = dict(day=day, comparable=complete, closed=10, closed_net=-20, net=-20,
                         status="finished" if complete else "incomplete",
                         screens={"first_only": dict(net=10, kept=8, skipped=2)})
            remember(self.memory, source, setup, "local", facts, self.proposal, "")
            return facts
        first = "2026-01-01"
        add(first, "replay")
        self.memory.execute("UPDATE lessons SET recorded='2026-01-03'")
        add("2026-01-02")
        add("2026-01-04", "replay")
        add("2026-01-05", setup="v6")
        add("2026-01-06", complete=False)
        self.assertEqual(lessons(self.memory)[0]["validation"], {"state":"collecting"})
        add("2026-01-07")
        add("2026-01-08")
        with self.assertRaises(ValueError):
            review(self.memory, first, "approve")
        sample = add("2026-01-09")
        review(self.memory, first, "approve")
        row = lessons(self.memory)[0]
        self.assertEqual(row["decision"], "approve")
        self.assertEqual(row["validation"]["days"], 3)
        self.assertEqual(len(row["replays"]), 1)
        sample["screens"]["first_only"]["net"] = -1
        self.assertEqual(validate("first_only", [sample]*3)["state"], "failed screen")
