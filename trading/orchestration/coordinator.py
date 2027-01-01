"""Coordinate market data, strategy, AI, risk and execution, and after-close evaluation."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta

from trading.market_data.alpaca import NY
from trading.learn import learn_closed
from trading.orchestration import market
from trading.orchestration.session import process_quotes, tick
from trading.orchestration.shadow import ShadowMonitor
from trading.orchestration.watchlist import DailyWatchlist
from trading.storage.reports import report

from trading.agents import leader_context, performance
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

        self.agents_strategy = "v8"
        self.watchlist = self.shadow = None
        self.learning_state = "idle"
        self.learning_day = self.learning_job = None
        self.learning_attempts = self.deferred_reviews = 0

    def start_trial(self, root, config, dates):
        self.root, self.dates = root, dates
        if "agents" in self.db:
            row = self.db["agents"].execute("SELECT config FROM trial").fetchone()
            self.agents_strategy = json.loads(row[0]).get("agents_strategy", "v8")
        self.watchlist = DailyWatchlist(root, config)
        self.shadow = ShadowMonitor(self.db)

    def cycle(self, clock, stop_flag):
        """Return heartbeat state and sleep time (0 aligns to next minute, None finishes)."""
        at = clock()
        states = [tick(db, at) for db in self.db.values()]
        opening = next((a for a, b in self.dates if a - timedelta(minutes=90) <= at < b), None)
        selected = market.selection(self.watchlist, self.db, at, opening) if opening else ()
        if selected:
            self.research_cycle(at, selected)
        held = market.carried(self.db)
        requested = tuple(dict.fromkeys((*selected, *sorted(held))))
        if "poll" in states and requested:
            raw = market.snapshot(self.db, requested, clock)
            if raw is not None:
                fractional = {r["symbol"] for r in self.watchlist.current["stocks"]
                              if r.get("fractionable") is True} if selected else set()
                # Run strategy and mandatory exits on each snapshot before queuing new reviews.
                process_quotes(self, clock(), raw, stop_flag.exists(), selected=selected,
                               fractionable=fractional)
        try:
            self.shadow.update()
        except Exception as exc:
            print("Shadow monitoring unavailable", type(exc).__name__, flush=True)
        for mode, db in self.db.items():
            report(db, self.root if mode == "rules" else self.root / mode,
                   compare_python=mode == "rules" and "poll" not in states)
        if "poll" not in states:
            self.daily_reviews()
            self.schedule_learning()
        busy = bool(self.after_close or self.learning_job)
        state = "daily analysis" if busy else states[0]
        if all(s == "done" for s in states):
            return state, 2 if busy or self.shadow.pending else None
        return state, 2 if opening and self.watchlist.pending and not selected and not held else 0

    def schedule_learning(self):
        """Schedule one idempotent read-only job per close, including restart catch-up."""
        if "agents" not in self.db:
            return
        if self.learning_job:
            if not self.learning_job.done():
                return
            try:
                self.learning_state = self.learning_job.result()
            except Exception as exc:
                print("Learning unavailable", type(exc).__name__, flush=True)
                self.learning_state = "retry"
            self.learning_job = None
        day = self.db["agents"].execute("""SELECT max(day) FROM days
                WHERE status IN ('finished','incomplete') AND scans>0""").fetchone()[0]
        if not day:
            return
        if day != self.learning_day:
            self.learning_day, self.learning_attempts = day, 0
        elif self.learning_state != "retry":
            return
        if self.learning_attempts >= 3:
            self.learning_state = "failed"
            return
        self.learning_attempts += 1
        self.learning_state = "running"
        self.learning_job = self.pool.submit(learn_closed, self.root / "agents", self.decision.model)

    def close(self):
        if self.watchlist:
            self.watchlist.close()
            self.shadow.close()
        self.news_pool.shutdown(wait=False, cancel_futures=True)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def model_label(self, mode):
        version = f"paper-{self.agents_strategy}" if mode == "agents" else VERSION
        return f"{self.decision.model.name} · {version}"

    def collect(self, now):
        for key, (future, at, evidence) in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[key]
            research = key == "research"
            db = self.db["agents" if research else key]
            model = "Alpaca" if research else self.model_label(key)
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
        if set(symbols) != set(self.symbols):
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
        if mode == "agents" and any("leader_context" in row for row in evidence.values()):
            leader_context.add_bars(evidence, at)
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
                self.model_label(mode), facts, result, error)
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

    def unchanged_holdings(self, now, evidence):
        """Defer only quiet HOLD-only batches. Never defer entry candidates or a SELL."""
        previous = self.active_review("agents", now)
        if (not previous or (now - previous.at).total_seconds() >= 300
                or previous.evidence.keys() != evidence.keys()):
            return False
        for symbol, row in evidence.items():
            old = previous.evidence[symbol]
            verdict = previous.verdicts.get(symbol)
            if (not row["held"] or not verdict or verdict.action != "HOLD"
                    or any(row.get(k) != old.get(k) for k in
                           ("held", "entry", "signals", "watchlist", "headlines"))
                    or abs(row["bid"] - old["bid"]) * 10000 >= old["bid"] * 25
                    or abs(row.get("cost_bps", 0) - old.get("cost_bps", 0)) >= 10
                    or abs(row["change_bps"] - old["change_bps"]) >= 25):
                return False
        return True

    def schedule(self, mode, now, shortlist):
        if mode == "rules" or not shortlist or not self.due(mode, now, 120):
            return
        if mode == "agents":
            if not self.news or (now - self.news[0]).total_seconds() > 360:
                return
            evidence = {s: dict(o, headlines=self.news[1].get(s, [])) for s,o in shortlist.items()}
            if self.unchanged_holdings(now, evidence):
                self.deferred_reviews += 1
                return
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
