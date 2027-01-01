"""Apply the synchronous agent sequence to one portfolio."""
from trading.agents.allocation import AllocationAgent
from trading.agents.execution import ExecutionAgent
from trading.agents.risk import RiskAgent
from trading.agents.scanner import MarketScanner
from trading.agents.technical import TechnicalAgent, research_context


def scan(book, raw, now, opening, closing, config, paused=False, *, mode="rules",
         review=None, shortlist=None, fractionable=()):
    """Synchronous part of orchestration. No I/O or model calls on the risk path."""
    quotes = MarketScanner.collect(book, raw, now, opening, config)
    if quotes is None:
        return []
    observations = TechnicalAgent.analyze(book, quotes)
    risk = RiskAgent(book, config, paused, (closing - now).total_seconds() <= 900, quotes, fractionable)
    risk.shutdown()
    execution = ExecutionAgent(risk, now)
    events, candidates, approved = [], [], {}
    for s, pair in quotes.items():
        if not pair:
            events.append((s, "SKIP", "missing, stale or invalid quote", "", 0, 0, 0))
            continue
        o = observations[s]
        hits = ", ".join(o["signals"])
        position = book["holdings"].get(s)
        v = review.match(s, o, position, now) if review and mode != "rules" else None
        if position:
            reason = risk.exit_reason(position, o["bid"], now)
            if not reason and mode == "agents" and v and v.action == "SELL":
                reason = "model exit: " + v.reason
            if reason:
                events.append(execution.sell(s, o["bid"], reason))
            else:
                events.append((s, "HOLD", v.reason if v else "in range", hits, 0, 0, 0))
        elif not hits:
            reason = "warming up" if len(book["history"][s]) < 16 else "no signal"
            events.append((s, "WAIT", reason, "", 0, 0, 0))
        elif mode != "rules" and (blocked := risk.authorize(s, *pair, preview=True)[0]):
            events.append((s, "REJECT", blocked, hits, 0, 0, 0))
        elif mode != "rules" and (not v or v.action != "BUY" or v.score < 60):
            reason = "no matching fresh review"
            if v:
                reason = v.challenge or f"{v.action} {v.score}: {v.reason}"
            events.append((s, "REJECT", reason, hits, 0, 0, 0))
        else:
            candidates.append(s)
            approved[s] = v

    for s in AllocationAgent.rank(observations, candidates, approved if mode == "agents" else None):
        event = execution.buy(s, observations[s], ", ".join(observations[s]["signals"]))
        if event[1] == "BUY" and approved[s]:
            v = approved[s]
            event = (s, "BUY", f"approved · {v.score} · {v.reason}", *event[3:])
        events.append(event)
    if shortlist is not None and not risk.shutdown():
        # Preview skips only the position-count cap so C can consider rotation.
        eligible = {s: o for s, o in observations.items() if s in book["holdings"]
                    or (o["signals"] and not risk.authorize(s, o["bid"], o["ask"], preview=True)[0])}
        shortlist.update(AllocationAgent.shortlist(book, eligible))
        if mode == "agents":
            research_context(book, observations, shortlist, config)
    return events
