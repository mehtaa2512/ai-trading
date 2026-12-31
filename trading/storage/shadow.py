"""Join entry-time indicators to realized results, including repeated purchases."""
import json

from trading.agents.shadow import RVOL_THRESHOLD


def comparison(db, day):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='shadow'").fetchone():
        return [], []
    rows, held = [], {}
    for at, symbol, action, price, pnl, quote, raw in db.execute("""
        SELECT d.at,d.symbol,d.action,d.fill_cents,d.pnl_cents,d.quote,s.metrics
        FROM decisions d LEFT JOIN shadow s ON d.at=s.at AND d.symbol=s.symbol
        WHERE d.action IN ('BUY','SELL') AND d.at>=? ORDER BY d.rowid""", (day,)):
        if action == "SELL":
            if symbol in held:
                held.pop(symbol)["Realized ($)"] = pnl/100
            continue
        if at[:10] != day:
            continue
        m = json.loads(raw) if raw else {}
        pair = json.loads(quote)
        mid = (float(pair["bp"])+float(pair["ap"]))/2
        checks = [m["rvol"] >= RVOL_THRESHOLD if "rvol" in m else None,
                  mid > m["vwap"] if "vwap" in m else None,
                  min(m["SPY"], m["QQQ"]) > 0 if "SPY" in m and "QQQ" in m else None]
        checks.append(all(checks) if None not in checks else None)
        row = {"Entry (ET)": at[:19], "Stock": symbol, "Fill ($)": price/100, "Mid ($)": mid,
               "RVOL": m.get("rvol"), "VWAP ($)": m.get("vwap"),
               "SPY %": m.get("SPY"), "QQQ %": m.get("QQQ"),
               "Realized ($)": None}
        for name, value in zip(FILTERS, checks):
            row[name] = ("Pending" if raw is None else "Unknown") if value is None else (
                "Keep" if value else "Skip")
        rows.append(row)
        held[symbol] = row
    summary = []
    for name in FILTERS:
        closed = [r for r in rows if r["Realized ($)"] is not None]
        skipped = [r for r in closed if r[name] == "Skip"]
        summary.append({"Filter": name, "Closed": len(closed), "Skipped": len(skipped),
                        "Unscored": sum(r[name] in ("Unknown", "Pending") for r in closed),
                        "Skipped winners": sum(r["Realized ($)"] > 0 for r in skipped),
                        "Skipped losers": sum(r["Realized ($)"] < 0 for r in skipped),
                        "P&L change ($)": round(-sum(r["Realized ($)"] for r in skipped), 2)})
    return summary, rows


FILTERS = ("Volume", "Above VWAP", "Market", "All three")
