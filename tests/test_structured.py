import unittest
from unittest.mock import patch

from trading.agents.decision import DecisionAgent
from trading.agents.technical import research_context
from trading.agents.tools import definitions
from trading.config.settings import DEFAULTS
from trading.models.ollama import Ollama


class StructuredReviewTests(unittest.TestCase):
    def setUp(self):
        self.evidence = {
            "AAA":dict(held=False, signals=["15m breakout"], change_bps=60, headlines=[]),
            "BBB":dict(held=True, signals=[], change_bps=10, headlines=[{"headline":"Example"}])}
        self.model = Ollama()
        self.rows = {
            "AAA":dict(action="BUY", score=75, reason="steady rise", priority=3,
                       news="unknown:0", research="no news"),
            "BBB":dict(action="HOLD", score=55, reason="test", priority=0,
                       news="neutral:1", research="example")}

    @patch.object(Ollama, "generate")
    def test_bounded_menu(self, generate):
        for requests in ([], ["get_company_news:AAA"]*5, ["get_company_news:ZZZ"],
                         ["get_financial_statements:AAA"], ["order:BBB"], [{}]):
            generate.return_value = dict(requests=requests)
            with self.assertRaises(ValueError):
                self.model.plan(self.evidence, definitions(self.evidence, False))
        generate.return_value = dict(requests=["get_company_news:AAA","get_company_news:AAA",
                                               "get_market_sentiment"])
        calls = self.model.plan(self.evidence, definitions(self.evidence, False))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["function"]["arguments"], {"symbol":"AAA"})
        self.assertEqual(calls[1]["function"]["arguments"], {})
        self.assertEqual(generate.call_args.args[1]["properties"]["requests"]["maxItems"], 4)
        self.assertNotIn("Example", str(generate.call_args))

    @patch.object(Ollama, "generate")
    def test_news_options_are_per_ticker(self, generate):
        generate.return_value = self.rows
        reviews = DecisionAgent(self.model).evaluate(self.evidence)
        self.assertEqual(reviews["AAA"].action, "BUY")
        self.assertEqual(reviews["BBB"].citation, 1)
        fields = generate.call_args.args[1]["properties"]
        self.assertEqual(fields["AAA"]["properties"]["news"]["enum"], ["unknown:0"])
        self.assertNotIn("BUY", fields["BBB"]["properties"]["action"]["enum"])
        for s, tag in [("AAA","positive:1"), ("BBB","neutral:0"), ("BBB","unknown:1"),
                       ("BBB","positive:2")]:
            generate.return_value = {**self.rows, s:dict(self.rows[s], news=tag)}
            with self.assertRaises(ValueError):
                DecisionAgent(self.model).evaluate(self.evidence)
        generate.return_value = {"AAA":self.rows["AAA"]}
        with self.assertRaises(ValueError):
            DecisionAgent(self.model).evaluate(self.evidence)

    @patch.object(Ollama, "generate")
    def test_adverse_news_still_blocks_entries(self, generate):
        self.evidence["AAA"]["headlines"] = [{"headline":"negative"}]
        for tag in ("negative:1","mixed:1"):
            generate.return_value = {**self.rows, "AAA":dict(self.rows["AAA"], news=tag)}
            self.assertEqual(DecisionAgent(self.model).evaluate(self.evidence)["AAA"].action, "WAIT")

    def test_relative_momentum_windows_and_cost(self):
        observations = {s:dict(change_bps=i*10) for i,s in enumerate("ABCDE")}
        history = {s:[100]*6 for s in observations}
        history["E"] = [100]*10+[101,102,102,103,103,104]
        row = dict(bid=9999,ask=10001,change_bps=40)
        research_context(dict(history=history), observations, {"E":row}, DEFAULTS)
        self.assertEqual(row["prior_10m_bps"],100)
        self.assertEqual(row["up_steps"],3)
        self.assertEqual(row["relative_5m_bps"],20)
        self.assertEqual(row["cost_bps"],7)
