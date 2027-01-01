"""Portfolio C learning. Only fixed, inspectable entry filters may be proposed."""
from collections import Counter
from datetime import datetime

from trading.storage.postmortem import signal_outcomes, summary

RULES = {
    "delay_open": "Skip entries in the first 30 minutes of the session",
    "first_only": "Keep only the first purchase of each symbol per session",
    "breakout": "Require a 15-minute breakout at entry",
}
PROMPT = """Review numeric paper trading evidence only. Pick one supplied rule for an
offline experiment, or observe if evidence is weak. Look for recurring losses,
not a single best result. Use only facts through the given day. All P&L is cents.
Screening keeps the original exits and sizes without replacement purchases.
Horizon counts overlap. A missed rise may be untradable. Partial days are exploratory.
Give one short rationale and one limitation, each at most 35 words. Never claim a
future profit, change risk limits, recommend an order or issue instructions."""
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["rule", "rationale", "limitation"],
          "properties": {"rule": {"enum": ["observe", *RULES]},
                         "rationale": {"type": "string"}, "limitation": {"type": "string"}}}


def evidence(db, day):
    start, status, scans, expected, pnl, positions = db.execute(
        "SELECT opening,status,scans,expected,pnl_cents,open_positions FROM days WHERE day=?",
        (day,)).fetchone()
    if status not in ("finished", "incomplete") or not scans:
        raise ValueError("Session has not closed")
    rows = signal_outcomes(db, day)
    entries = [r for r in rows if r["Action"] == "BUY" and r["Minutes"] == 15]
    seen = set()
    screens = {rule: dict(kept=0, net=0, skipped=0, skipped_losses=0) for rule in RULES}
    closed = []
    for row in entries:
        if row["Realized USD"] is None:
            continue
        net = round(row["Realized USD"] * 100)
        closed.append(net)
        elapsed = datetime.fromisoformat(row["Time ET"]) - datetime.fromisoformat(start)
        keep = dict(delay_open=elapsed.total_seconds() >= 1800, first_only=row["Stock"] not in seen,
                    breakout="15m breakout" in row["Strategy"].split(", "))
        seen.add(row["Stock"])
        for rule, stats in screens.items():
            if keep[rule]:
                stats["kept"] += 1
                stats["net"] += net
            else:
                stats["skipped"] += 1
                stats["skipped_losses"] += int(net < 0)
    coverage = status == "finished" and scans == expected and not positions
    comparable = coverage and len(closed) == len(entries) and sum(closed) == pnl
    horizons = [r for r in summary(rows) if r["Group"] in ("Purchased", "Review WAIT")]
    return dict(day=day, status=status, scans=scans, expected=expected, comparable=comparable,
                net=pnl, closed=len(closed), wins=sum(n > 0 for n in closed),
                closed_net=sum(closed), screens=screens, horizons=horizons)


def propose(model, facts, history):
    if not facts["closed"]:
        return dict(rule="observe", rationale="No closed purchases.", limitation="No entry sample.")
    previous = [{k: row[k] for k in ("day", "status", "closed", "closed_net", "screens")}
                for row in history[-10:]]
    payload = dict(rules=RULES, session=facts, previous=previous)
    result = model.propose_experiment(PROMPT, SCHEMA, payload)
    if (not isinstance(result, dict) or set(result) != set(SCHEMA["required"])
            or any(not isinstance(v, str) or not 0 < len(v.strip()) <= 400 for v in result.values())
            or result["rule"] not in ("observe", *RULES)):
        raise ValueError("Invalid learning proposal")
    return result


def validate(rule, future):
    """Only later complete trial sessions on the same setup are eligible."""
    if rule not in RULES:
        return {"state": "observe"}
    totals = Counter()
    for day in future:
        if not day["comparable"] or not day["closed"]:
            continue
        result = day["screens"][rule]
        totals.update(days=1, kept=result["kept"], skipped=result["skipped"],
                      baseline=day["net"], filtered=result["net"],
                      improved=int(result["net"] > day["net"]))
    state = "collecting"
    if totals["days"] >= 3 and totals["kept"] >= 20 and totals["skipped"] >= 3:
        passed = (totals["filtered"] > max(0, totals["baseline"])
                  and totals["improved"] > totals["days"] / 2)
        state = "awaiting review" if passed else "failed screen"
    return dict(state=state, **totals)
