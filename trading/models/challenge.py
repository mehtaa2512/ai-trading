"""Optional, veto-only second opinion for paper entries. Off by default."""
import json
import os
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from http.client import HTTPSConnection

from trading.config.settings import ROOT
from trading.market_data.alpaca import NY
from trading.models.prompts import CHALLENGE

MODEL = "gpt-6.2-sol"
# Reserve five cents even on timeouts. Never refund an ambiguous request.
RESERVE_CENTS = 5
DAILY_CENTS = 100
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["allow", "reason"],
          "properties": {"allow": {"type": "boolean"}, "reason": {"type": "string"}}}


def reserve(path, day):
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS charges(
            day TEXT, reserved INTEGER, input_tokens INTEGER, output_tokens INTEGER)""")
        total = db.execute("SELECT COALESCE(SUM(reserved),0) FROM charges WHERE day=?",
                           (day,)).fetchone()[0]
        if total + RESERVE_CENTS > DAILY_CENTS:
            return None
        return db.execute("INSERT INTO charges(day,reserved) VALUES(?,?)",
                          (day, RESERVE_CENTS)).lastrowid


class Challenge:
    def __init__(self, path=ROOT.parent / "review-budget.sqlite"):
        self.path = path

    def request(self, symbol, observation, verdict, at):
        key = os.getenv("OPENAI_API_KEY")
        now = datetime.now(NY)
        if not key or not 0 <= (now-at).total_seconds() <= 120 or at.date() != now.date():
            raise ValueError("Missing credentials or expired evidence")
        # Only derived features. No headlines, account details or free-form model text.
        features = dict(symbol=symbol, change_bps=observation["change_bps"],
                        spread_bps=round((observation["ask"]/observation["bid"]-1)*10000, 2),
                        signals=observation["signals"], sentiment=verdict.sentiment)
        body = json.dumps(dict(model=MODEL, store=False, service_tier="default",
                               instructions=CHALLENGE, input=json.dumps(features),
                               reasoning={"effort": "low"}, max_output_tokens=1024,
                               text={"format": dict(type="json_schema", name="challenge",
                                                    schema=SCHEMA, strict=True)}))
        if len(body) > 2500:
            raise ValueError("Oversized challenge")
        row = reserve(self.path, now.date().isoformat())
        if row is None:
            return False, "daily reservation limit"
        conn = HTTPSConnection("api.openai.com", timeout=15)
        try:
            conn.request("POST", "/v1/responses", body,
                         {"Content-Type": "application/json", "Authorization": "Bearer " + key})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError("Review unavailable")
            data = json.load(response)
        finally:
            conn.close()
        usage = data["usage"]
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("UPDATE charges SET input_tokens=?,output_tokens=? WHERE rowid=?",
                       (usage["input_tokens"], usage["output_tokens"], row))
        if data.get("status") != "completed":
            raise ValueError("Incomplete review")
        message, = [v for v in data["output"] if v["type"] == "message"]
        part, = message["content"]
        if part["type"] != "output_text":
            raise ValueError("Unexpected content")
        result = json.loads(part["text"])
        if (set(result) != {"allow", "reason"} or type(result["allow"]) is not bool
                or not isinstance(result["reason"], str) or not 0 < len(result["reason"].strip()) <= 300):
            raise ValueError("Invalid challenge")
        return result["allow"], result["reason"]

    def apply(self, reviews, evidence, at):
        for s, v in list(reviews.items()):
            if v.action != "BUY" or not 60 <= v.score < 70:
                continue
            try:
                allow, reason = self.request(s, evidence[s], v, at)
            except Exception as exc:
                allow, reason = False, type(exc).__name__
            reviews[s] = replace(v, action="BUY" if allow else "WAIT",
                                 challenge=f"{MODEL} {'pass' if allow else 'veto'} · {reason}")
        return reviews
