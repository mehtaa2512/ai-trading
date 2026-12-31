"""Validate model recommendations and check that they still apply."""
from dataclasses import dataclass, replace
from datetime import datetime

from trading.models.provider import ReviewModel


@dataclass(frozen=True)
class Verdict:
    action: str
    score: int
    reason: str
    sentiment: str = "unknown"
    citation: int = 0
    research: str = ""
    priority: int = 0
    challenge: str = ""


class DecisionAgent:
    def __init__(self, model: ReviewModel):
        self.model = model

    def evaluate(self, evidence, *, trace=None):
        if trace:
            # Keep cached headline evidence untouched for freshness comparisons.
            evidence = {s: dict(o, headlines=list(o["headlines"])) for s, o in evidence.items()}
            for call in trace:
                if call["name"] == "get_company_news" and call["status"] == "ok":
                    headlines = evidence[call["symbol"]]["headlines"]
                    for article in call["data"]:
                        if not any(h["headline"][:160] == article["title"] for h in headlines):
                            headlines.append(dict(time=article["time"], source=article["source"],
                                                  headline=article["title"]))
        result = self.model.review(evidence, trace=trace) if trace else self.model.review(evidence)
        if not isinstance(result, dict) or set(result) != {"reviews"} or not isinstance(result["reviews"], list):
            raise ValueError("Invalid response")
        reviews = {}
        research = any("headlines" in o for o in evidence.values())
        fields = {"symbol", "action", "score", "reason"}
        if research:
            fields.update(("sentiment", "citation", "research", "priority"))
        for item in result["reviews"]:
            if not isinstance(item, dict) or set(item) != fields:
                raise ValueError("Invalid assessment")
            s = item["symbol"]
            if not isinstance(s, str) or s not in evidence or s in reviews:
                raise ValueError("Unexpected symbol")
            allowed = ("SELL", "HOLD") if evidence[s]["held"] else ("BUY", "WAIT")
            v = Verdict(**{k: value for k, value in item.items() if k != "symbol"})
            if research:
                if (type(v.citation) is not int or not 0 <= v.citation <= len(evidence[s]["headlines"])
                        or v.sentiment not in ("unknown", "negative", "positive", "neutral", "mixed")
                        or (v.citation == 0) != (v.sentiment == "unknown")
                        or not isinstance(v.research, str) or not 0 < len(v.research.strip()) <= 300
                        or type(v.priority) is not int or not 0 <= v.priority <= 5):
                    raise ValueError("Invalid research or priority")
            if (v.action not in allowed or type(v.score) is not int or not 0 <= v.score <= 100
                    or not isinstance(v.reason, str) or not 0 < len(v.reason.strip()) <= 500):
                raise ValueError("Invalid recommendation")
            if research and v.action == "BUY" and (v.sentiment in ("negative", "mixed")
                                                     or not v.priority):
                v = replace(v, action="WAIT", reason="Conflicting evidence or zero priority")
            if trace and any(t["status"] == "unavailable" and t["symbol"] in (None, s)
                             for t in trace):
                v = replace(v, action="HOLD" if evidence[s]["held"] else "WAIT",
                            reason="Requested research unavailable")
            reviews[s] = v
        if reviews.keys() != evidence.keys():
            raise ValueError("Incomplete review")
        return reviews


@dataclass
class Review:
    at: datetime
    evidence: dict
    verdicts: dict[str, Verdict]

    def match(self, symbol, observation, position, now):
        prior = self.evidence.get(symbol)
        if not prior or not 0 <= (now - self.at).total_seconds() <= 300:
            return None
        if prior["held"] != bool(position) or prior["entry"] != (position or {}).get("entry"):
            return None
        if not position and not set(prior["signals"]).intersection(observation["signals"]):
            return None
        if abs(observation["bid"] - prior["bid"]) * 10000 > 50 * prior["bid"]:
            return None
        return self.verdicts.get(symbol)
