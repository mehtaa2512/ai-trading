"""After-close learning job and offline review commands."""
import argparse
import fcntl
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from trading.agents.learning import evidence, propose
from trading.config.settings import ROOT
from trading.market_data.alpaca import NY
from trading.models.provider import configured_model
from trading.storage.learning import connect_memory, lessons, remember, review

MEMORY = ROOT / "agents" / "learning.sqlite"


def observe(memory, journal, model, source):
    with closing(sqlite3.connect(journal.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        dates = db.execute("""SELECT day FROM days WHERE status IN ('finished','incomplete')
                              AND scans>0 ORDER BY day""").fetchall()
        for (day,) in dates:
            prior = lessons(memory)
            old = next((r for r in prior if r["day"] == day), None)
            if old and (not old["error"] or old["attempts"] >= 3 or old["source"] != source):
                continue
            versions = db.execute("""SELECT DISTINCT model FROM assessments WHERE agent='agents'
                                     AND substr(at,1,10)=? ORDER BY model""", (day,)).fetchall()
            config = json.loads(db.execute("SELECT config FROM trial").fetchone()[0])
            setup = json.dumps([versions, config], sort_keys=True)
            facts = evidence(db, day)
            if len(versions) != 1:
                facts["comparable"] = False
            history = [r["facts"] for r in prior if r["day"] < day and r["setup"] == setup]
            try:
                result, error = propose(model, facts, history), ""
            except Exception as exc:
                result, error = {}, type(exc).__name__
            remember(memory, source, setup, model.name, facts, result, error)
            print(day, source, error or result["rule"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["import", "list", "approve", "reject"])
    parser.add_argument("items", nargs="*")
    parser.add_argument("--memory", type=Path, default=MEMORY)
    args = parser.parse_args()
    with closing(connect_memory(args.memory)) as memory:
        if args.command in ("approve", "reject"):
            if len(args.items) != 1:
                parser.error("Provide one session date")
            review(memory, args.items[0], args.command)
            print("Research decision recorded. Trading rules unchanged.")
        elif args.command == "list":
            print(json.dumps(lessons(memory), indent=2))
        elif args.command == "import":
            model = configured_model()
            for item in args.items:
                observe(memory, Path(item), model, "replay")


def learn_closed(folder, model):
    """Run on a worker thread with its own connections, never the trading connection."""
    with (folder / "learning.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock.truncate(0)
        lock.write(datetime.now(NY).isoformat())
        lock.flush()
        with closing(connect_memory(folder / "learning.sqlite")) as memory:
            observe(memory, folder / "journal.sqlite", model, "trial")
            failures = [r for r in lessons(memory) if r["source"] == "trial" and r["error"]]
            if any(row["attempts"] < 3 for row in failures):
                return "retry"
            return "failed" if failures else "complete"


if __name__ == "__main__":
    main()
