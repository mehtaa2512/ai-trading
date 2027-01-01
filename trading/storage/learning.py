"""Private learning memory. No trade executor reads this database."""
import json
import sqlite3
from datetime import datetime

from trading.agents.learning import validate
from trading.market_data.alpaca import NY


def connect_memory(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS lessons(
        day TEXT PRIMARY KEY, source TEXT, setup TEXT, learner TEXT, recorded TEXT,
        facts TEXT, proposal TEXT, error TEXT, attempts INTEGER,
        decision TEXT, reviewed TEXT, review_evidence TEXT)""")
    return db


def remember(db, source, setup, learner, facts, proposal, error):
    with db:
        db.execute("""INSERT INTO lessons
            (day,source,setup,learner,recorded,facts,proposal,error,attempts)
            VALUES(?,?,?,?,?,?,?,?,1)
            ON CONFLICT(day) DO UPDATE SET proposal=excluded.proposal,error=excluded.error,
            learner=excluded.learner,recorded=excluded.recorded,attempts=attempts+1
            WHERE lessons.error!='' AND lessons.attempts<3 AND lessons.setup=excluded.setup
            AND lessons.source=excluded.source AND lessons.facts=excluded.facts""",
            (facts["day"], source, setup, learner, datetime.now(NY).isoformat(),
             json.dumps(facts), json.dumps(proposal), error))


def lessons(db):
    records = []
    for day, source, setup, recorded, facts, proposal, error, attempts, decision in db.execute(
            """SELECT day,source,setup,recorded,facts,proposal,error,attempts,decision
               FROM lessons ORDER BY day"""):
        records.append(dict(day=day, source=source, setup=setup, recorded=recorded,
                            facts=json.loads(facts), proposal=json.loads(proposal),
                            error=error, attempts=attempts, decision=decision))
    for i, record in enumerate(records):
        later = [r for r in records[i+1:] if r["setup"] == record["setup"]]
        rule = record["proposal"].get("rule")
        record["replays"] = [dict(day=r["day"], status=r["facts"]["status"],
                                  baseline=r["facts"]["closed_net"], **r["facts"]["screens"][rule])
                             for r in later if r["source"] == "replay" and rule in r["facts"]["screens"]]
        future = [r["facts"] for r in later if r["source"] == "trial"
                  and r["day"] > record["recorded"][:10]]
        record["validation"] = validate(record["proposal"].get("rule"), future)
    return records


def review(db, day, decision):
    if decision not in ("approve", "reject"):
        raise ValueError("Invalid review")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = next((r for r in lessons(db) if r["day"] == day), None)
        if not row or row["decision"] or row["validation"]["state"] == "observe":
            raise ValueError("No outstanding proposal")
        if decision == "approve" and row["validation"]["state"] != "awaiting review":
            raise ValueError("Insufficient independent evidence")
        db.execute("UPDATE lessons SET decision=?,reviewed=?,review_evidence=? WHERE day=?",
                   (decision, datetime.now(NY).isoformat(), json.dumps(row["validation"]), day))
