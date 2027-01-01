import unittest

from trading.agents.risk import RiskAgent
from trading.agents.execution import ExecutionAgent
from trading.config.settings import DEFAULTS
from trading.models import prompts
from trading.portfolio.book import portfolio
from trading.portfolio.objective import daily_result
from tests.test_trial import OPEN


class ObjectiveTest(unittest.TestCase):
    def test_scoring(self):
        def score(start, pnl, status="finished", held=0):
            return daily_result(dict(pnl_cents=pnl, equity_cents=start+pnl, status=status,
                                     open_positions=held))["target_status"]
        self.assertEqual(score(20000, 1999), "fail")
        self.assertEqual(score(20000, 2000), "pass")
        self.assertEqual(score(20000, 2500), "pass")
        self.assertEqual(score(20001, 2000), "fail")
        self.assertEqual(score(22000, 2000), "fail")
        self.assertEqual(score(20000, 0), "fail")
        self.assertEqual(score(20000, -600), "fail")
        self.assertEqual(score(20000, 2500, "running"), "in progress")
        self.assertEqual(score(20000, 2500, "incomplete"), "unscored")
        self.assertEqual(score(20000, 2500, held=1), "unscored")
        for prompt in (prompts.DECISION, prompts.PLAN, prompts.DAILY, prompts.CHALLENGE):
            self.assertIn("10%", prompt)

    def test_aggressive_limits_and_shutdown(self):
        book = portfolio(DEFAULTS)
        risk = RiskAgent(book, DEFAULTS, False, False, {}, {"ABC"})
        execution = ExecutionAgent(risk, OPEN)
        execution.buy("ABC", dict(bid=9997, ask=9998), "breakout")
        p = book["holdings"]["ABC"]
        self.assertEqual((book["cash"],p["qty"],p["stop"],p["target"]), (15000,0.5,9800,10400))
        self.assertEqual(risk.exit_reason(p, 9800, OPEN), "stop")
        self.assertEqual(risk.exit_reason(p, 10400, OPEN), "target")
        p["mark"] = 8800
        self.assertEqual(risk.shutdown(), "daily loss")
        execution.sell("ABC", 8800, "daily loss")
        self.assertEqual(risk.authorize("ABC", 9997, 9998)[0], "daily loss")
