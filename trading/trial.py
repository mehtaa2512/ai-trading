"""Command-line entry point and market polling loop."""
import argparse
import fcntl
import os
import json
import time
from datetime import datetime
from pathlib import Path

from .agents.universe import universe
from .agents.leadership import HYBRID_VERSIONS, NAME as LEADERSHIP
from .agents.tools import ResearchTools
from .config.credentials import load_paper_keys
from .config.settings import DEFAULTS, MODES, ROOT, directory
from .market_data import alpaca as feed
from .models.challenge import Challenge
from .models.prompts import VERSION
from .models.provider import configured_model
from .orchestration.coordinator import Orchestrator
from .storage.journal import connect, initialize
from .storage.reports import report


def now():
    return datetime.now(feed.NY)


def heartbeat(coordinator, state, watchlist):
    at = now()
    data = dict(rules_strategy=coordinator.watchlist.config.get("rules_strategy", "original"),
                agents_strategy=coordinator.agents_strategy,
                learning=coordinator.learning_state, deferred_reviews=coordinator.deferred_reviews,
                shadow_signals=True, screen_error=watchlist.error, screening=bool(watchlist.pending),
                selection="intraday-v1", research_tools=True, tool_monitoring=True, fundamentals=coordinator.tools.fmp, listed=len(watchlist.current["stocks"]) if watchlist.current else 0,
                at=at.isoformat(), state=state, version=VERSION,
                model=coordinator.decision.model.name, paid=bool(coordinator.challenge),
                pending=list(coordinator.pending), failures=coordinator.failures,
                paused=[k for k, until in coordinator.cooldown.items() if until > at])
    temp = ROOT / "worker.tmp"
    temp.write_text(json.dumps(data))
    temp.replace(ROOT / "worker.json")


def select_rules_strategy(db, choice):
    return _select_strategy(db, "rules_strategy", choice, ("original", LEADERSHIP))


def select_agents_strategy(db, choice):
    return _select_strategy(db, "agents_strategy", choice, ("v8", *HYBRID_VERSIONS))


def _select_strategy(db, key, choice, allowed):
    """Each portfolio owns its policy. Omission on restart preserves the journal."""
    config = json.loads(db.execute("SELECT config FROM trial").fetchone()[0])
    current = config.get(key, allowed[0])
    if choice is None or choice == current:
        return current
    if choice not in allowed:
        raise ValueError(f"Unknown {key}")
    with db:
        if db.execute("SELECT 1 FROM days WHERE scans>0 LIMIT 1").fetchone():
            raise SystemExit("Cannot change a strategy after the first scan.")
        config[key] = choice
        db.execute("UPDATE trial SET config=?", (json.dumps(config),))
    return choice


def run():
    parser = argparse.ArgumentParser(description="Live IEX quotes, local virtual cash only")
    parser.add_argument("command", choices=["check", "run", "report", "stop", "resume"])
    parser.add_argument("--days", type=int, choices=range(5, 11), default=5)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--rules-strategy", choices=("original", LEADERSHIP))
    parser.add_argument("--agents-strategy", choices=("v8", *HYBRID_VERSIONS))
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
            initialize(other, dates, {k: v for k, v in config.items() if k != "rules_strategy"})
        databases[mode] = other
    policy = select_rules_strategy(db, args.rules_strategy)
    config["rules_strategy"] = policy
    agents_policy = select_agents_strategy(databases["agents"], args.agents_strategy)
    print("Portfolio A strategy:", policy)
    print("Portfolio C strategy:", agents_policy)
    paid = os.getenv("TRADING_OPENAI_REVIEW") == "1"
    if paid and not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Optional review requires OPENAI_API_KEY")
    enable_fmp = os.getenv("TRADING_FMP") == "1"
    if enable_fmp and not os.getenv("FMP_API_KEY"):
        raise SystemExit("Set FMP_API_KEY or disable TRADING_FMP")
    tools = ResearchTools(fmp=enable_fmp)
    coordinator = Orchestrator(databases, configured_model(), Challenge() if paid else None, tools)
    coordinator.start_trial(ROOT, config, dates)
    print("Optional OpenAI veto:", "enabled" if paid else "disabled")
    print("Review model:", coordinator.decision.model.name)
    print("Local simulation. Scheduled sessions:", db.execute(
        "SELECT day FROM days ORDER BY day").fetchall(), flush=True)
    try:
        while True:
            state, delay = coordinator.cycle(now, flag)
            heartbeat(coordinator, state, coordinator.watchlist)
            if delay is None:
                print("Trial ended. Review the three daily reports.")
                return
            time.sleep(delay or 60 - time.time() % 60)
    finally:
        coordinator.close()
        for conn in databases.values():
            conn.close()
        lock.close()


if __name__ == "__main__":
    run()
