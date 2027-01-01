"""Read-only Portfolio C research metrics, grouped by review date in New York."""
import json
from collections import Counter, defaultdict

from trading.agents.tools import DESCRIPTIONS


def entry_outcomes(db):
    """Match each full exit to its entry, including exits on a later day."""
    entries = defaultdict(list)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='entry_reviews'").fetchone():
        return entries
    positions = {}
    for symbol, action, pnl, review in db.execute("""
        SELECT d.symbol,d.action,d.pnl_cents,e.review_at FROM decisions d
        LEFT JOIN entry_reviews e ON d.at=e.at AND d.symbol=e.symbol
        WHERE d.action IN ('BUY','SELL') ORDER BY d.rowid"""):
        if action == "BUY":
            positions[symbol] = review
        else:
            origin = positions.pop(symbol, None)
            if origin:
                entries[origin].append((symbol, pnl))
    for symbol, origin in positions.items():
        if origin:
            entries[origin].append((symbol, None))
    return entries


def usage(db, day=None):
    reviews, batches = {}, {}
    for at, agent, model, result, error in db.execute("""
            SELECT at,agent,model,result,error FROM assessments
            WHERE agent IN ('agents','tools') AND (? IS NULL OR substr(at,1,10)=?)
            ORDER BY at DESC""", (day, day)):
        if agent == "tools":
            batches[at] = (model, json.loads(result))
        else:
            reviews[at] = (json.loads(result), error)
    entries = entry_outcomes(db) if reviews else {}
    decisions = []
    failures = Counter()
    for at, (verdicts, error) in reviews.items():
        if error:
            failures[error] += 1
            continue
        filled = {s for s, _ in entries.get(at, [])}
        for symbol, verdict in verdicts.items():
            decisions.append(dict(
                review_et=at, symbol=symbol, action=verdict.get("action"),
                score=verdict.get("score"), priority=verdict.get("priority"),
                eligible=verdict.get("action") == "BUY" and verdict.get("score", 0) >= 60,
                bought=symbol in filled, reason=verdict.get("reason", "")))
    calls = []
    for at, (model, batch) in batches.items():
        verdicts, error = reviews.get(at, ({}, "Pending or missing"))
        for tool in batch:
            target = tool["symbol"]
            relevant = {s: v for s, v in verdicts.items() if not target or s == target}
            buys = [(s, pnl) for s, pnl in entries.get(at, []) if not target or s == target]
            closed = [pnl for _, pnl in buys if pnl is not None]
            calls.append(dict(
                review_et=at, model=model, tool=tool["name"], scope=target or "All",
                status=tool["status"], source=tool.get("source", "unknown"),
                ms=tool.get("elapsed_ms"), review_error=error,
                verdicts=", ".join(f"{s} {v.get('action', '?')}" for s, v in relevant.items()),
                purchased=", ".join(s for s, _ in buys), buys=len(buys), closed=len(closed),
                pnl_usd=sum(closed)/100 if closed else None))
    summary = []
    for name in DESCRIPTIONS:
        rows = [r for r in calls if r["tool"] == name]
        times = [r["ms"] for r in rows if r["ms"] is not None]
        closed = sum(r["closed"] for r in rows)
        summary.append(dict(
            tool=name, calls=len(rows), reviews=len({r["review_et"] for r in rows}),
            ok=sum(r["status"] == "ok" for r in rows),
            empty=sum(r["status"] == "no_data" for r in rows),
            unavailable=sum(r["status"] == "unavailable" for r in rows),
            cached=sum(r["source"] == "cache" for r in rows),
            avg_ms=round(sum(times)/len(times)) if times else None,
            buys=sum(r["buys"] for r in rows), closed=closed,
            pnl_usd=round(sum(r["pnl_usd"] or 0 for r in rows), 2) if closed else None))
    return dict(reviews=len(reviews), failed=sum(failures.values()), errors=dict(failures),
                decisions=decisions,
                fmp=sum(r["source"] == "FMP" for r in calls), summary=summary, calls=calls)
