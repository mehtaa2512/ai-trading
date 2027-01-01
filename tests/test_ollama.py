"""Opt-in local integration. No network services other than loopback Ollama."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading.agents.tools import ResearchTools
from trading.config.settings import DEFAULTS
from trading.models.provider import configured_model
from trading.orchestration.coordinator import Orchestrator
from trading.config.settings import MODES
from trading.orchestration.session import process_quotes, tick
from trading.storage.journal import connect, initialize
from tests.test_trial import OPEN, CLOSE, MIN, quote


@unittest.skipUnless(os.getenv("TEST_OLLAMA") == "1", "opt-in local inference")
class OllamaIntegration(unittest.TestCase):
    def test_local_workflow(self):
        with tempfile.TemporaryDirectory() as root:
            dbs = {mode: connect(Path(root)/mode) for mode in MODES}
            tools = ResearchTools()
            tools.read = lambda *args: None  # The real planner runs against empty local fixtures.
            co = Orchestrator(dbs, configured_model(), tools=tools)
            try:
                for db in dbs.values():
                    initialize(db, [(OPEN, CLOSE)], DEFAULTS)
                with patch("trading.market_data.alpaca.news", return_value=[
                        dict(created_at=OPEN.isoformat(), symbols=["AAPL"],
                             headline="Synthetic earnings release for test only")]):
                    co.research_cycle(OPEN+14*MIN, ("AAPL", "MSFT"))
                    co.pending["research"][0].result(timeout=3)
                for i in range(16):
                    at = OPEN+i*MIN
                    raw = {s: quote(at, 10 if i < 15 else 10.1) for s in ["AAPL","MSFT"]}
                    peers = {s: quote(at) for s in ("IBM", "AMD", "INTC")}
                    process_quotes(co, at, {**raw, **peers})
                for key in ["review", "agents"]:
                    co.pending[key][0].result(timeout=125)
                co.collect(at+MIN)
                self.assertEqual(dbs["agents"].execute("SELECT count(*) FROM assessments "
                                                       "WHERE agent='tools'").fetchone()[0], 1)
                for key in ["review", "agents"]:
                    self.assertEqual(set(co.reviews[key].verdicts), set(raw))
                    print(key, co.reviews[key].verdicts)
                for db in dbs.values():
                    tick(db, CLOSE)
                co.daily_reviews()
                for future, _ in co.after_close.values():
                    future.result(timeout=150)
                co.daily_reviews()
                self.assertFalse(co.after_close)
                for db in dbs.values():
                    self.assertEqual(db.execute("SELECT count(*) FROM assessments "
                                                "WHERE agent='daily' AND error=''").fetchone()[0], 1)
            finally:
                co.close()
                for db in dbs.values():
                    db.close()
