"""Apply the synchronous agent sequence to one portfolio."""
from trading.agents import leadership
from trading.agents.allocation import AllocationAgent
from trading.agents.direction import DirectionAgent
from trading.agents.execution import ExecutionAgent
from trading.agents.risk import EXIT_WINDOW_SECONDS, RiskAgent
from trading.agents.scanner import MarketScanner
from trading.agents.technical import TechnicalAgent


def scan(book, raw, now, opening, closing, config, paused=False, *, mode="rules",
         review=None, shortlist=None, fractionable=()):
    """Synchronous part of orchestration. No I/O or model calls on the risk path."""
    quotes = MarketScanner.collect(book, raw, now, opening, config)
    if quotes is None:
        return []
    observations = TechnicalAgent.analyze(book, quotes)
    hybrid = mode == "agents" and config.get("agents_strategy") in leadership.HYBRID_VERSIONS
    use_leadership = hybrid or (mode == "rules" and config.get("rules_strategy") == leadership.NAME)
    if hybrid:
        # A veto applies only to the exact nomination, never another scan or a holding.
        planned = book.get("leadership", {}).get("pending")
        if not planned or not review or review.at.isoformat() != planned.get("at"):
            review = None
    if use_leadership:
        leadership.prepare(book, observations, quotes, now, opening, config)
    if mode == "agents":
        DirectionAgent.assess(book, observations, config, len(quotes))
    closing_window = (closing - now).total_seconds() <= EXIT_WINDOW_SECONDS
    risk = RiskAgent(book, config, paused, closing_window, quotes, fractionable)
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
            if not reason and (mode == "agents" or use_leadership):
                reason = risk.trailing_exit(position, o["bid"])
            if not reason and mode == "agents" and not hybrid and v and v.action == "SELL":
                reason = "model exit: " + v.reason
            if reason:
                events.append(execution.sell(s, o["bid"], reason))
            else:
                events.append((s, "HOLD", v.reason if v else "in range", hits, 0, 0, 0))
        elif not hits:
            if hybrid and book["leadership"].get("pending", {}).get("symbol") == s:
                reason = "hour leader nominated"
            elif hybrid:
                bids = book["leadership"]["history"].get(s, [])
                reason = "warming up" if len(bids) < leadership.WINDOW else "no signal"
            else:
                reason = "warming up" if len(book["history"][s]) < 16 else "no signal"
            events.append((s, "WAIT", reason, "", 0, 0, 0))
        elif mode != "rules" and (blocked := risk.authorize(s, *pair, preview=True)[0]):
            events.append((s, "REJECT", blocked, hits, 0, 0, 0))
        elif mode == "agents" and not hybrid and (blocked := DirectionAgent.block(o)):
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
        o = observations[s]
        labels = list(o["signals"])
        if mode == "agents" and not hybrid and o.get("prior_10m_bps", 0) < 0 < o["change_bps"]:
            labels.append("rebound")  # Attribution only. Never creates an entry.
        event = execution.buy(s, o, ", ".join(labels))
        if event[1] == "BUY" and use_leadership:
            book["leadership"]["traded"].append(s)
            event = (s, "BUY", f"confirmed hour leader · score {o['strength']:.6f}", *event[3:])
        if event[1] == "BUY" and approved[s]:
            v = approved[s]
            reason = f"approved · {v.score} · {v.reason}"
            if hybrid:
                reason = f"{event[2]} · {reason}"
            event = (s, "BUY", reason, *event[3:])
        events.append(event)
    if shortlist is not None and not risk.shutdown():
        if hybrid:
            shortlist.update(leadership.review_candidate(book, observations, risk, opening, now, closing))
            return events
        # Preview skips only the position-count cap so C can consider rotation.
        eligible = {s: o for s, o in observations.items() if s in book["holdings"]
                    or (o["signals"] and (mode != "agents" or not DirectionAgent.block(o))
                        and not risk.authorize(s, o["bid"], o["ask"], preview=True)[0])}
        shortlist.update(AllocationAgent.shortlist(book, eligible))
    return events
