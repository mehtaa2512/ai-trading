"""Command-line entry point and market polling loop."""
import argparse
import json
import time
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

from .config.credentials import load_paper_keys
from .config.settings import DEFAULTS, MODES, ROOT, directory
from .market_data import alpaca as feed
from .models.provider import configured_model
from .orchestration.coordinator import Orchestrator
from .orchestration.session import process_quotes, tick
from .storage.journal import connect, initialize
from .storage.reports import report


def now():
    return datetime.now(feed.NY)


def run():
    parser = argparse.ArgumentParser(description="Live IEX quotes, local virtual cash only")
    parser.add_argument("command", choices=["check", "run", "report", "stop", "resume"])
    parser.add_argument("--days", type=int, choices=range(5, 11), default=5)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    db = connect()
    flag = ROOT / "STOP"
    if args.command == "stop":
        flag.touch()
        return
    if args.command == "resume":
        flag.unlink(missing_ok=True)
        return
    if args.command == "report":
        for mode in MODES:
            root = directory(mode)
            if (root / "journal.sqlite").exists():
                report(connect(root), root)
                print(mode, (root / "daily.csv").read_text())
        return
    load_paper_keys()
    existing = db.execute("SELECT 1 FROM trial").fetchone()
    if args.command == "check" or not existing:
        sessions = feed.calendar(now().date())
        latest = feed.quotes()
        if not latest or not sessions:
            raise SystemExit("No market calendar or quotes returned.")
        print(f"IEX returned {len(latest)} symbols. Quotes can be stale outside regular hours.")
        if args.command == "check":
            return
        upcoming = [(a,b) for a,b in sessions if a >= now()][:args.days]
        if len(upcoming) != args.days:
            raise SystemExit("Insufficient upcoming sessions.")
        config = DEFAULTS.copy()
        if args.config:
            overrides = json.loads(args.config.read_text())
            for key, value in overrides.items():
                if key not in config or type(value) != int or not 0 < value <= (
                        10**10 if key == "capital" else 9999):
                    raise SystemExit(f"Invalid parameter {key}")
            config.update(overrides)
        initialize(db, upcoming, config)
    databases = {"rules": db}
    dates = [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a,b in
             db.execute("SELECT opening,closing FROM days ORDER BY day")]
    config = json.loads(db.execute("SELECT config FROM trial").fetchone()[0])
    for mode in MODES[1:]:
        other = connect(directory(mode))
        if not other.execute("SELECT 1 FROM trial").fetchone():
            if db.execute("SELECT SUM(scans) FROM days").fetchone()[0]:
                raise SystemExit("Archive the existing rules-only trial before comparing portfolios.")
            initialize(other, dates, config)
        databases[mode] = other
    coordinator = Orchestrator(databases, configured_model())
    print("Review model:", coordinator.decision.model.name)
    print("Local simulation. Scheduled sessions:", db.execute(
        "SELECT day FROM days ORDER BY day").fetchall(), flush=True)
    try:
        while True:
            at = now()
            states = [tick(conn, at) for conn in databases.values()]
            if any(-5400 <= (at - a).total_seconds() and at < b for a,b in dates):
                coordinator.research_cycle(at)
            if "poll" in states:
                try:
                    raw = feed.quotes()
                    if not isinstance(raw, dict):
                        raise ValueError("Invalid response")
                except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
                    message = str(error) if type(error) is OSError else type(error).__name__
                    print(now(), message, flush=True)
                    for conn in databases.values():
                        with conn:
                            conn.execute("INSERT INTO errors VALUES(?,?)", (now().isoformat(), message))
                else:
                    process_quotes(coordinator, now(), raw, flag.exists())
            for mode, conn in databases.items():
                report(conn, directory(mode))
            if all(state == "done" for state in states):
                print("Trial ended. Review the three daily reports.")
                return
            time.sleep(60 - time.time() % 60)
    finally:
        coordinator.close()


if __name__ == "__main__":
    run()
