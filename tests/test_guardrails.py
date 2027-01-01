import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_trial import OPEN, CLOSE, MIN, quote
from trading.agents.allocation import AllocationAgent
from trading.agents.decision import DecisionAgent, Verdict
from trading.agents.performance import evaluate
from trading.config.settings import DEFAULTS
from trading.market_data.alpaca import NY
from trading.models.challenge import Challenge, reserve
from trading.orchestration.coordinator import Orchestrator
from trading.orchestration.pipeline import scan
from trading.portfolio.book import portfolio
from trading.storage.journal import connect


class Guardrails(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "charges.sqlite"

    def test_budget_is_atomic(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(lambda _: reserve(self.path, "2027-01-04"), range(30)))
        self.assertEqual(sum(r is not None for r in outcomes), 20)
        self.assertIsNone(reserve(self.path, "2027-01-04"))
        self.assertIsNotNone(reserve(self.path, "2027-01-05"))

    @patch.dict("os.environ", OPENAI_API_KEY="test")
    @patch("trading.models.challenge.HTTPSConnection")
    def test_paid_review_is_veto_only(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        data = {"status": "completed", "usage": {"input_tokens": 450, "output_tokens": 111},
                "output": [{"type": "message", "content": [{"type": "output_text",
                            "text": '{"allow":false,"reason":"weak"}'}]}]}
        response.read.return_value = json.dumps(data).encode()
        evidence = {"AAPL": dict(signals=["5m momentum"], bid=4000, ask=4001, change_bps=60,
                                 headlines=["private headline"])}
        reviews = {"AAPL": Verdict("BUY", 65, "private reason"),
                   "MSFT": Verdict("WAIT", 63, "test"), "INTC": Verdict("SELL", 25, "test")}
        challenge = Challenge(self.path)
        result = challenge.apply(reviews.copy(), evidence, datetime.now(NY))
        self.assertEqual([v.action for v in result.values()], ["WAIT", "WAIT", "SELL"])
        connection.assert_called_once()
        self.assertNotIn("private", connection.return_value.request.call_args.args[2])
        response.status = 429
        result = challenge.apply(reviews.copy(), evidence, datetime.now(NY))
        self.assertEqual(result["AAPL"].action, "WAIT")
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT SUM(reserved),SUM(output_tokens) FROM charges").fetchone(),
                         (10, 111))

    def test_research_bound_to_evidence(self):
        model = Mock()
        item = dict(symbol="AAPL", action="BUY", score=99, reason="test", priority=3,
                    sentiment="negative", research="Mixed results", citation=1)
        model.review.return_value = {"reviews": [item]}
        evidence = {"AAPL": dict(held=False, headlines=["Results"])}
        self.assertEqual(DecisionAgent(model).evaluate(evidence)["AAPL"].action, "WAIT")
        item["citation"] = 2
        with self.assertRaises(ValueError):
            DecisionAgent(model).evaluate(evidence)
        item.update(citation=1, priority=6)
        with self.assertRaises(ValueError):
            DecisionAgent(model).evaluate(evidence)

    def test_priority_and_affordability(self):
        book, shortlist = portfolio(DEFAULTS), {}
        for i in range(16):
            at = OPEN+i*MIN
            raw = {s: quote(at, price + (i == 15)) for s,price in [("AAPL", 200), ("INTC", 10)]}
            raw.update({s: quote(at) for s in ("IBM", "AMD", "MSFT")})
            scan(book, raw, at, OPEN, CLOSE, DEFAULTS, mode="agents", shortlist=shortlist)
        self.assertEqual(list(shortlist), ["INTC"])
        obs = {"AAPL": {"change_bps": 60}, "INTC": {"change_bps": 50}}
        reviews = {"AAPL": Verdict("BUY", 90, "test", priority=1),
                   "INTC": Verdict("BUY", 80, "test", priority=4)}
        self.assertEqual(AllocationAgent.rank(obs, list(obs), reviews), ["INTC","AAPL"])

    def test_circuit_opens_and_recovers(self):
        db = connect(self.root)
        self.addCleanup(db.close)
        model = Mock()
        model.name = "test"
        co = Orchestrator({"agents": db}, model)
        self.addCleanup(co.close)
        self.assertIsNone(co.challenge)
        for i in range(3):
            f = Future()
            f.set_exception(TimeoutError())
            co.pending["research"] = (f, OPEN+i*MIN, {})
            co.collect(OPEN+i*MIN)
        self.assertFalse(co.due("research", OPEN+3*MIN, 300))
        self.assertTrue(co.due("research", OPEN+7*MIN, 300))
        f = Future()
        f.set_result({})
        co.pending["research"] = (f, OPEN+7*MIN, {})
        co.collect(OPEN+7*MIN)
        self.assertFalse(co.failures)

    def test_daily_output_cannot_change_policy(self):
        model = Mock()
        model.evaluate_day.return_value = dict(observation="test", limitations="test",
                                               replay_check="test", stop=0)
        with self.assertRaises(ValueError):
            evaluate(model, {})
