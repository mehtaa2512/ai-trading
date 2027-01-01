"""Re-run the two Python policies on the same recorded tape, with fresh virtual cash."""
import json
from datetime import datetime
from itertools import groupby

from trading.storage.watchlists import revisions
from trading.agents.leadership import NAME
from trading.orchestration.pipeline import scan
from trading.portfolio.book import equity, portfolio


def compare(samples, opening, closing, config, fractional, *, screen=None):
    """Samples are chronological (time, raw quote map) pairs from one trading session."""
    expected = int((closing - opening).total_seconds() // 60)
    snapshots = list(samples)
    minutes = [int(t.timestamp() // 60) for t, _ in snapshots]
    if (minutes != sorted(set(minutes))
            or any(not opening <= t < closing for t, _ in snapshots)):
        raise ValueError("Invalid session samples")
    tape = []
    timeline = iter(revisions(screen)) if screen else iter(())
    upcoming = next(timeline, None)
    symbols = () if screen else None
    for at, quotes in snapshots:
        while upcoming and datetime.fromisoformat(upcoming.get("activated_at", upcoming["as_of"])) <= at:
            symbols = tuple(r["symbol"] for r in upcoming["stocks"])
            fractional = {r["symbol"] for r in upcoming["stocks"] if r.get("fractionable") is True}
            upcoming = next(timeline, None)
        tape.append((at, quotes, symbols, fractional))
    results, fills = [], []
    for strategy in ("original", NAME):
        for slip in (config["slip"], 2 * config["slip"]):
            cfg = dict(config, rules_strategy=strategy, slip=slip)
            book = portfolio(cfg)
            peak = cfg["capital"]
            exposure = drawdown = wins = closed = 0
            key = {"Date": str(opening.date()), "Strategy": strategy, "Slip bps": slip}
            missing = 0
            for at, raw, active, fractions in tape:
                # A counterfactual position can outlive both selection and recorded coverage.
                requested = (*active, *book["holdings"]) if active is not None else raw
                quotes = {s: raw.get(s) for s in requested}
                missing += sum(s not in raw for s in quotes)
                events = scan(book, quotes, at, opening, closing, cfg, fractionable=fractions)
                value = equity(book)
                peak = max(peak, value)
                drawdown = max(drawdown, peak - value)
                exposure += value - book["cash"]
                for symbol, action, reason, _, qty, price, pnl in events:
                    if action not in ("BUY", "SELL"):
                        continue
                    wins += int(pnl > 0)
                    closed += int(action == "SELL")
                    fills.append({**key, "Time ET": at.isoformat(), "Stock": symbol, "Action": action,
                                  "Shares": qty, "Price USD": price/100, "Net USD": pnl/100, "Reason": reason})
            results.append({**key, "Scans": len(minutes), "Expected": expected,
                            "Complete": len(minutes) == expected and not book["holdings"] and not missing,
                            "Unrecorded quotes": missing,
                            "Closed": closed, "Wins": wins, "Open": len(book["holdings"]),
                            "Average invested USD": exposure / max(1, len(minutes)) / 100,
                            "Max drawdown USD": drawdown/100, "Net USD": (equity(book)-cfg["capital"])/100})
    return results, fills


def from_journal(db, screen):
    day = screen["day"]
    start, end, status = db.execute("SELECT opening,closing,status FROM days WHERE day=?", (day,)).fetchone()
    if status not in ("finished", "incomplete") or screen["stage"] != "confirmed":
        raise ValueError("Expected a closed session and confirmed watchlist")
    config = json.loads(db.execute("SELECT config FROM trial").fetchone()[0])
    rows = db.execute("""SELECT at,symbol,quote FROM decisions WHERE at>=? AND at<? ORDER BY rowid""",
                      (start, end))

    def samples():
        for stamp, group in groupby(rows, key=lambda row: row[0]):
            quotes = {s: json.loads(raw) for _, s, raw in group}
            yield datetime.fromisoformat(stamp), quotes

    return compare(samples(), datetime.fromisoformat(start), datetime.fromisoformat(end), config, (), screen=screen)
