"""Command-line entry point and market polling loop."""
import argparse
import fcntl
import os
import json
import time
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

from .agents.universe import universe
from .agents.tools import ResearchTools
from .orchestration.watchlist import DailyWatchlist
from .orchestration.shadow import ShadowMonitor
from .config.credentials import load_paper_keys
from .config.settings import DEFAULTS, MODES, ROOT, directory
from .market_data import alpaca as feed
from .models.challenge import Challenge
from .models.prompts import VERSION
from .models.provider import configured_model
from .orchestration.coordinator import Orchestrator
from .orchestration.session import process_quotes, tick
from .storage.journal import connect, initialize
from .storage.reports import report


def now():
    return datetime.now(feed.NY)


def heartbeat(coordinator, state, watchlist):
    at = now()
    data = dict(shadow_signals=True, screen_error=watchlist.error, screening=bool(watchlist.pending),
                selection="daily-v1", research_tools=True, tool_monitoring=True, fundamentals=coordinator.tools.fmp, listed=len(watchlist.current["stocks"]) if watchlist.current else 0,
                at=at.isoformat(), state=state, version=VERSION,
                model=coordinator.decision.model.name, paid=bool(coordinator.challenge),
                pending=list(coordinator.pending), failures=coordinator.failures,
                paused=[k for k, until in coordinator.cooldown.items() if until > at])
    temp = ROOT / "worker.tmp"
    temp.write_text(json.dumps(data))
    temp.replace(ROOT / "worker.json")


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
    if args.command == "run":
        lock = (ROOT / "worker.lock").open("a+")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another trading worker is already running.")
    load_paper_keys()
    existing = db.execute("SELECT 1 FROM trial").fetchone()
    if args.command == "check" or not existing:
        sessions = feed.calendar(now().date())
        candidates = universe(feed.assets())
        if not candidates:
            raise SystemExit("No active US stocks returned.")
        latest = feed.quotes(candidates[:50])
        if not latest or not sessions:
            raise SystemExit("No market calendar or quotes returned.")
        print(f"{len(candidates)} candidates. IEX returned {len(latest)} test quotes. Quotes can be stale outside regular hours.")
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
    paid = os.getenv("TRADING_OPENAI_REVIEW") == "1"
    if paid and not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Optional review requires OPENAI_API_KEY")
    watchlist = DailyWatchlist(ROOT, config)
    enable_fmp = os.getenv("TRADING_FMP") == "1"
    if enable_fmp and not os.getenv("FMP_API_KEY"):
        raise SystemExit("Set FMP_API_KEY or disable TRADING_FMP")
    tools = ResearchTools(fmp=enable_fmp)
    coordinator = Orchestrator(databases, configured_model(), Challenge() if paid else None, tools)
    shadow = ShadowMonitor(databases)
    print("Optional OpenAI veto:", "enabled" if paid else "disabled")
    print("Review model:", coordinator.decision.model.name)
    print("Local simulation. Scheduled sessions:", db.execute(
        "SELECT day FROM days ORDER BY day").fetchall(), flush=True)
    try:
        while True:
            at = now()
            states = [tick(conn, at) for conn in databases.values()]
            opening = next((a for a, b in dates if -5400 <= (at-a).total_seconds() and at < b), None)
            selected = ()
            if opening:
                previous_error = watchlist.error
                selected = watchlist.update(at, opening)
                if watchlist.error and watchlist.error != previous_error:
                    for conn in databases.values():
                        with conn:
                            conn.execute("INSERT INTO errors VALUES(?,?)", (at.isoformat(), watchlist.error))
                if selected:
                    coordinator.research_cycle(at, selected)
            held = {s for conn in databases.values()
                    for s in json.loads(conn.execute("SELECT book FROM trial").fetchone()[0])["holdings"]}
            requested = tuple(dict.fromkeys((*selected, *sorted(held))))
            if "poll" in states and requested:
                try:
                    raw = feed.quotes(requested)
                    if not isinstance(raw, dict):
                        raise ValueError("Invalid response")
                except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
                    message = str(error) if type(error) is OSError else type(error).__name__
                    print(now(), message, flush=True)
                    for conn in databases.values():
                        with conn:
                            conn.execute("INSERT INTO errors VALUES(?,?)", (now().isoformat(), message))
                else:
                    fractionable = {r["symbol"] for r in watchlist.current["stocks"]
                                    if r.get("fractionable") is True} if selected else set()
                    process_quotes(coordinator, now(), raw, flag.exists(), selected=selected,
                                   fractionable=fractionable)
            try:
                shadow.update()
            except Exception as exc:
                print("Shadow monitoring unavailable", type(exc).__name__, flush=True)
            for mode, conn in databases.items():
                report(conn, directory(mode))
            if "poll" not in states:
                coordinator.daily_reviews()
            heartbeat(coordinator, "daily analysis" if coordinator.after_close else states[0], watchlist)
            if opening and watchlist.pending and not held:
                # Resume on completion to capture the opening minute, without blocking exits.
                time.sleep(2)
                continue
            if all(state == "done" for state in states):
                if coordinator.after_close or shadow.pending:
                    time.sleep(2)
                    continue
                print("Trial ended. Review the three daily reports.")
                return
            time.sleep(60 - time.time() % 60)
    finally:
        shadow.close()
        watchlist.close()
        coordinator.close()
        for conn in databases.values():
            conn.close()
        lock.close()


if __name__ == "__main__":
    run()
