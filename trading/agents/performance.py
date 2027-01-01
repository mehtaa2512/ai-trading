"""Read-only after-close analysis. Never feed model commentary into trading."""
from trading.models.ollama import DAILY_FIELDS
from trading.portfolio.objective import daily_result
from trading.storage.daily import daily_details


def session_evidence(db, day):
    record = db.execute("""SELECT status,scans,expected,requested_quotes,valid_quotes,buys,sells,
                          open_positions,realized_cents,pnl_cents,equity_cents FROM days
                          WHERE day=?""", (day,))
    facts = dict(zip([x[0] for x in record.description], record.fetchone()))
    facts.update(daily_result(facts))
    _, trades = daily_details(db)[day]
    # Exclude all untrusted headlines and free-form reasons from the postmortem.
    fields = ("Stock", "Shares", "Buy ($)", "Sell ($)", "Day P&L ($)", "Strategy")
    facts["trades"] = [{k: t[k] for k in fields} for t in trades[:15]]
    facts["date"] = day
    return facts


def evaluate(model, facts):
    result = model.evaluate_day(facts)
    if (not isinstance(result, dict) or set(result) != set(DAILY_FIELDS)
            or any(not isinstance(v, str) or not 0 < len(v.strip()) <= 600 for v in result.values())):
        raise ValueError("Invalid daily review")
    return result
