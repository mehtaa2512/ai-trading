"""Join a nomination to its own evidence and the next clock minute, even on quiet days."""
import json
from datetime import datetime


def leader_reviews(db, day):
    nominations = {}
    pending = {}
    for stamp, symbol, action, reason in db.execute("""
            SELECT at,symbol,action,reason FROM decisions
            WHERE substr(at,1,10)=? ORDER BY rowid""", (day,)):
        minute = int(datetime.fromisoformat(stamp).timestamp() // 60)
        if (minute, symbol) in pending:
            row = pending.pop((minute, symbol))
            row.update({"Next scan": action, "Execution reason": reason})
        if reason == "hour leader nominated":
            row = nominations[stamp] = {
                "Time ET": stamp[11:19], "Stock": symbol, "Verdict": "No review", "Score": None,
                "Next scan": "No sample", "Execution reason": "", "Model reason": "",
                **{f"{n}m bps": None for n in (5, 15, 30, 60)},
                "RVOL": None, "Bid vs VWAP bps": None, "Rise to break even bps": None,
                "Minutes to exit window": None, "From high bps": None, "Rebound bps": None,
                "Break-even bid cents": None, "VWAP cents": None, "Bars before ET": None}
            pending[minute+1, symbol] = row
    if not nominations:
        return []
    for stamp, evidence, result, error in db.execute("""
            SELECT at,evidence,result,error FROM assessments
            WHERE agent='agents' AND substr(at,1,10)=?""", (day,)):
        row = nominations.get(stamp)
        if row is None:
            continue
        symbol = row["Stock"]
        context = json.loads(evidence).get(symbol, {}).get("leader_context", {})
        verdict = json.loads(result).get(symbol, {})
        changes = context.get("bid_change_bps", {})
        row.update({"Verdict": verdict.get("action", "Unavailable"), "Score": verdict.get("score"),
                    "Model reason": error or verdict.get("reason", ""),
                    **{f"{n}m bps": changes.get(str(n)) for n in (5, 15, 30, 60)},
                    "RVOL": context.get("recent_rvol"), "Bid vs VWAP bps": context.get("bid_vs_vwap_bps"),
                    "Rise to break even bps": context.get("bid_rise_to_even_bps"),
                    "Minutes to exit window": context.get("minutes_to_exit_window"),
                    "From high bps": context.get("from_high_bps"),
                    "Rebound bps": context.get("rebound_from_trough_bps"),
                    "Break-even bid cents": context.get("breakeven_bid_cents"),
                    "VWAP cents": context.get("session_vwap_cents"),
                    "Bars before ET": context.get("bars_before", "")[11:19]})
    return list(nominations.values())
