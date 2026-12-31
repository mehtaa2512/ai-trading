"""Schedule background research and model reviews."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from trading.agents.decision import DecisionAgent, Review
from trading.agents.research import ResearchAgent
from trading.storage.journal import log


class Orchestrator:
    def __init__(self, databases, model):
        self.db = databases
        self.decision = DecisionAgent(model)
        self.research = ResearchAgent()
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.pending = {}
        self.last = {}
        self.reviews = {}
        self.news = None

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)

    def collect(self, now):
        for key, (future, at, evidence) in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[key]
            research = key == "research"
            db = self.db["agents" if research else key]
            model = "Alpaca" if research else self.decision.model.name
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
                continue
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
        return key not in self.pending and (key not in self.last or
                (now - self.last[key]).total_seconds() >= seconds)

    def research_cycle(self, now):
        self.collect(now)
        if self.due("research", now, 300):
            self.pending["research"] = (self.pool.submit(self.research.collect, now), now, {})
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
            self.pending[mode] = (self.pool.submit(self.decision.evaluate, evidence), now, evidence)
            self.last[mode] = now
