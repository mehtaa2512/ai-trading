"""Validate model recommendations and check that they still apply."""
from dataclasses import dataclass
from datetime import datetime

from trading.models.provider import ReviewModel


@dataclass(frozen=True)
class Verdict:
    action: str
    score: int
    reason: str


class DecisionAgent:
    def __init__(self, model: ReviewModel):
        self.model = model

    def evaluate(self, evidence):
        result = self.model.review(evidence)
        if not isinstance(result, dict) or set(result) != {"reviews"} or not isinstance(result["reviews"], list):
            raise ValueError("Invalid response")
        reviews = {}
        for item in result["reviews"]:
            if not isinstance(item, dict) or set(item) != {"symbol", "action", "score", "reason"}:
                raise ValueError("Invalid assessment")
            s = item["symbol"]
            if not isinstance(s, str) or s not in evidence or s in reviews:
                raise ValueError("Unexpected symbol")
            allowed = ("SELL", "HOLD") if evidence[s]["held"] else ("BUY", "WAIT")
            v = Verdict(item["action"], item["score"], item["reason"])
            if (v.action not in allowed or type(v.score) is not int or not 0 <= v.score <= 100
                    or not isinstance(v.reason, str) or not 0 < len(v.reason.strip()) <= 500):
                raise ValueError("Invalid recommendation")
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
