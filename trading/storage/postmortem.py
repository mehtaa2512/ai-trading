"""Read-only, same-session diagnostics for purchases and rejected entry signals."""
import json
from collections import defaultdict
from datetime import datetime
from math import ceil
from statistics import mean

from trading.agents.scanner import price_pair

HORIZONS = (5, 15, 30)


def decision_group(action, reason):
    if action == "BUY":
        return "Purchased"
    if reason.startswith("WAIT "):
        return "Review WAIT"
    if reason.startswith("BUY "):
        return "Low score"
    if reason == "no matching fresh review":
        return "No fresh match"
    if reason in ("weak watchlist", "insufficient market coverage"):
        return "Watchlist"
    if reason in ("momentum below twice costs", "insufficient relative strength"):
        return "Strength or cost"
    return "Other blocks"


def signal_outcomes(db, day):
    """Use actual fills for buys and hypothetical ask fills for rejects."""
    opening, closing, status = db.execute(
        "SELECT opening,closing,status FROM days WHERE day=?", (day,)).fetchone()
    if status not in ("finished", "incomplete"):
        return []
    start = datetime.fromisoformat(opening)
    close_minute = int(datetime.fromisoformat(closing).timestamp() // 60)
    config = json.loads(db.execute("SELECT config FROM trial").fetchone()[0])
    quotes, signals, held = {}, [], {}
    for stamp, symbol, action, reason, strategy, fill, pnl, raw in db.execute(
            """SELECT at,symbol,action,reason,strategy,fill_cents,pnl_cents,quote
               FROM decisions WHERE at>=? AND at<? ORDER BY rowid""", (opening, closing)):
        at = datetime.fromisoformat(stamp)
        minute = int(at.timestamp() // 60)
        pair = price_pair(json.loads(raw), at, start, config)
        if pair:
            quotes[symbol, minute] = pair[0]
        if action == "SELL" and symbol in held:
            held.pop(symbol).update({"Exit ET": stamp, "Realized USD": pnl / 100, "Exit reason": reason})
        if action not in ("BUY", "REJECT") or not pair:
            continue
        entry = fill if action == "BUY" else pair[1] + ceil(pair[1] * config["slip"] / 10000)
        row = {"Time ET": stamp, "Stock": symbol, "Action": action, "Group": decision_group(action, reason),
               "Reason": reason, "Strategy": strategy, "Entry cents": entry,
               "Exit ET": None, "Realized USD": None, "Exit reason": None}
        signals.append((minute, row))
        if action == "BUY":
            held[symbol] = row

    rows = []
    for minute, signal in signals:
        for horizon in HORIZONS:
            bid = quotes.get((signal["Stock"], minute + horizon))
            sell = bid - ceil(bid * config["slip"] / 10000) if bid else None
            entry = signal["Entry cents"]
            if minute + horizon >= close_minute:
                outcome = "Outside session"
            elif sell is None:
                outcome = "Missing quote"
            elif sell == entry:
                outcome = "Flat"
            elif signal["Action"] == "BUY":
                outcome = "Positive entry" if sell > entry else "Negative entry"
            else:
                outcome = "Missed rise" if sell > entry else "Avoided decline"
            rows.append({**signal, "Minutes": horizon, "Sell cents": sell, "Outcome": outcome,
                         "Return %": 100 * (sell / entry - 1) if sell is not None else None})
    return rows


def summary(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["Group"], row["Minutes"]].append(row["Return %"])
    results = []
    for (group, minutes), values in sorted(groups.items()):
        observed = [v for v in values if v is not None]
        results.append({"Group": group, "Minutes": minutes, "Signals": len(values),
                        "Measured": len(observed), "Up": sum(v > 0 for v in observed),
                        "Down": sum(v < 0 for v in observed), "Flat": observed.count(0),
                        "Unscored": len(values) - len(observed),
                        "Mean return %": round(mean(observed), 4) if observed else None})
    return results
