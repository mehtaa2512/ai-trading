import json
import tempfile
import unittest
from pathlib import Path

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.leadership import NAME, score
from trading.config.settings import DEFAULTS
from trading.orchestration.pipeline import scan
from trading.portfolio.book import portfolio
from trading.storage.journal import connect, initialize
from trading.storage.strategy_comparison import compare
from trading.trial import select_rules_strategy


class LeadershipTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(DEFAULTS, rules_strategy=NAME)
        self.book = portfolio(self.config)

    def sample(self, i, falling=False):
        at = OPEN + i * MIN
        return {s: quote(at, 20 + i * (.02 if s == "A" else -.01 if falling else .01))
                for s in "ABCDE"}

    def cycle(self, i, falling=False, paused=False, **changes):
        rows = self.sample(i, falling)
        rows.update(changes)
        return scan(self.book, rows, OPEN+i*MIN, OPEN, CLOSE, self.config, paused,
                    fractionable=set(rows))

    def test_confirm_on_next_quote_and_preserve_limits(self):
        for i in range(60):
            self.cycle(i)
        self.assertFalse(self.book["holdings"])
        self.assertEqual(self.book["leadership"]["pending"]["symbol"], "A")
        self.book = json.loads(json.dumps(self.book))
        self.cycle(60)
        self.assertEqual(list(self.book["holdings"]), ["A"])
        self.assertGreaterEqual(self.book["cash"], 15000)
        self.assertEqual(self.cycle(61, paused=True)[0][2], "emergency stop")
        for i in range(62, 91):
            self.cycle(i)
        self.assertNotIn("A", self.book["holdings"])
        self.assertEqual(self.book["entries"], 2)

    def test_drift_gap_or_missing_quote_cancels(self):
        for n, change in [(60, None), (60, quote(OPEN+60*MIN, 22)), (61, quote(OPEN+61*MIN, 21.22))]:
            self.book = portfolio(self.config)
            for i in range(60):
                self.cycle(i)
            self.cycle(n, A=change)
            self.assertFalse(self.book["holdings"])

    def test_single_spike_or_falling_breadth(self):
        self.assertEqual(score([2000]*55 + [2100]*5, 2101, 2), 0)
        self.assertEqual(score([2000+i//20 for i in range(60)], 2003, 2), 0)
        for i in range(61):
            self.cycle(i, falling=True)
        self.assertFalse(self.book["holdings"])

    def test_mandatory_stop_beats_trail(self):
        for i in range(61):
            self.cycle(i)
        self.cycle(61, A=quote(OPEN+61*MIN, 21.6))
        self.assertEqual(self.cycle(62, A=quote(OPEN+62*MIN, 20))[0][2], "stop")

    def test_comparison_and_immutable_selection(self):
        samples = [(OPEN+i*MIN, self.sample(i)) for i in range(61)]
        rows, fills = compare(samples, OPEN, CLOSE, DEFAULTS, set("ABCDE"))
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(not r["Complete"] for r in rows))
        self.assertTrue(any(f["Strategy"] == NAME for f in fills))
        with self.assertRaises(ValueError):
            compare(samples + samples[-1:], OPEN, CLOSE, DEFAULTS, set("ABCDE"))
        with tempfile.TemporaryDirectory() as folder:
            db = connect(Path(folder))
            try:
                initialize(db, [(OPEN, CLOSE)], DEFAULTS)
                select_rules_strategy(db, NAME)
                db.execute("UPDATE days SET scans=1")
                db.commit()
                self.assertEqual(select_rules_strategy(db, None), NAME)
                with self.assertRaises(SystemExit):
                    select_rules_strategy(db, "original")
            finally:
                db.close()
