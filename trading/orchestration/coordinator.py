"""Schedule background research and model reviews."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta

from trading.market_data.alpaca import NY

from trading.agents import performance
from trading.agents.tools import definitions
from trading.portfolio.book import equity
from trading.models.prompts import VERSION
from trading.agents.decision import DecisionAgent, Review
from trading.agents.research import ResearchAgent
from trading.storage.journal import log


class Orchestrator:
    def __init__(self, databases, model, challenge=None, tools=None):
        self.db = databases
        self.decision = DecisionAgent(model)
        self.research = ResearchAgent()
        self.challenge = challenge
        self.tools = tools
        self.traces = {}
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.news_pool = ThreadPoolExecutor(max_workers=1)
        self.after_close = {}
        self.pending = {}
        self.failures = {}
        self.cooldown = {}
        self.last = {}
        self.reviews = {}
        self.news = None
        self.symbols = ()

    def close(self):
        self.news_pool.shutdown(wait=False, cancel_futures=True)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def collect(self, now):
        for key, (future, at, evidence) in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[key]
            research = key == "research"
            db = self.db["agents" if research else key]
            model = "Alpaca" if research else f"{self.decision.model.name} · {VERSION}"
            trace = self.traces.pop(key, [])
            if trace:
                log(db, at, "tools", model, {"symbols": list(evidence)}, trace)
            try:
                result = future.result()
                if (now - at).total_seconds() > 300:
                    raise ValueError("Expired result")
            except Exception as exc:
                # A failed external dependency cannot enable a trade or prevent exits.
                if research:
                    self.news = None
                self.reviews.pop("agents" if research else key, None)
                log(db, at, key, model, evidence, {}, type(exc).__name__)
                self.last.pop(key, None)
                self.failures[key] = self.failures.get(key, 0) + 1
                if self.failures[key] >= 3:
                    self.cooldown[key] = now + timedelta(minutes=5)
                continue
            self.failures.pop(key, None)
            self.cooldown.pop(key, None)
            if research:
                self.news = (at, result)
                if "agents" in self.reviews:
                    previous = self.reviews["agents"]
                    if any(o["headlines"] != result.get(s, []) for s,o in previous.evidence.items()):
                        self.reviews.pop("agents")
                        self.last.pop("agents", None)
                log(db, at, key, model, evidence, result)
            else:
                self.reviews[key] = Review(at, evidence, result)
                log(db, at, key, model, evidence, {s: asdict(v) for s,v in result.items()})

    def due(self, key, now, seconds):
        if now < self.cooldown.get(key, now):
            return False
        return key not in self.pending and (key not in self.last or
                (now - self.last[key]).total_seconds() >= seconds)

    def research_cycle(self, now, symbols):
        if symbols != self.symbols:
            self.symbols = symbols
            self.news = None
            self.reviews.clear()
            for key, (future, _, _) in self.pending.items():
                future.cancel()
            self.pending.clear()
            self.traces.clear()
            self.last.clear()
        self.collect(now)
        if self.due("research", now, 300):
            self.pending["research"] = (self.news_pool.submit(self.research.collect, now, symbols), now, {})
            self.last["research"] = now

    def active_review(self, mode, now):
        review = self.reviews.get(mode)
        if mode == "agents":
            if not self.news or (now - self.news[0]).total_seconds() > 360:
                return None
            if review and any(o["headlines"] != self.news[1].get(s, [])
                              for s,o in review.evidence.items()):
                return None
        return review

    def evaluate(self, mode, evidence, at, portfolio, trace):
        if mode == "agents" and self.tools:
            calls = self.decision.model.plan(evidence, definitions(evidence, self.tools.fmp))
            trace.extend(self.tools.execute(calls, evidence, at, portfolio))
        # Keep operational telemetry out of model prompts.
        results = [{k: call[k] for k in ("name", "symbol", "status", "data")} for call in trace]
        reviews = self.decision.evaluate(evidence, trace=results)
        if mode == "agents" and self.challenge is not None:
            return self.challenge.apply(reviews, evidence, at)
        return reviews

    def daily_reviews(self):
        """Call only outside trading hours. Journal once per closed session per book."""
        for key, (future, facts) in list(self.after_close.items()):
            if not future.done():
                continue
            mode, day = key
            del self.after_close[key]
            try:
                result, error = future.result(), ""
            except Exception as exc:
                result, error = {}, type(exc).__name__
            log(self.db[mode], datetime.now(NY), "daily",
                f"{self.decision.model.name} · {VERSION}", facts, result, error)
        for mode, db in self.db.items():
            days = db.execute("""SELECT day FROM days WHERE status IN ('finished','incomplete')
                AND scans > 0 AND NOT EXISTS (SELECT 1 FROM assessments
                WHERE agent='daily' AND json_extract(evidence,'$.date')=days.day) ORDER BY day""")
            for (day,) in days:
                key = mode, day
                if key not in self.after_close:
                    facts = performance.session_evidence(db, day)
                    future = self.pool.submit(performance.evaluate, self.decision.model, facts)
                    self.after_close[key] = (future, facts)

    def schedule(self, mode, now, shortlist):
        if mode == "rules" or not shortlist or not self.due(mode, now, 120):
            return
        if mode == "agents":
            if not self.news or (now - self.news[0]).total_seconds() > 360:
                return
            evidence = {s: dict(o, headlines=self.news[1].get(s, [])) for s,o in shortlist.items()}
        else:
            evidence = {s: o for s,o in shortlist.items() if not o["held"]}
        if evidence:
            context = {}
            if mode == "agents" and self.tools:
                # Read only this paper book on the SQLite-owning thread.
                config, book = map(json.loads, self.db[mode].execute(
                    "SELECT config,book FROM trial").fetchone())
                context = dict(cash=book["cash"], equity=equity(book),
                               exposure=equity(book)-book["cash"],
                               entries_left=max(0, config["entries"]-book["entries"]),
                               holdings={s: p["qty"] for s, p in book["holdings"].items()})
            trace = self.traces[mode] = []
            future = self.pool.submit(self.evaluate, mode, evidence, now, context, trace)
            self.pending[mode] = (future, now, evidence)
            self.last[mode] = now
