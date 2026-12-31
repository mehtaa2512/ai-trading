"""Reconstruct daily stock contributions from the local whole-position journal."""
import csv
import json
from collections import defaultdict
from decimal import Decimal
from io import StringIO


def daily_details(db):
    """Use only the last valid bid available on each date, never a later quote."""
    events = defaultdict(list)
    for row in db.execute("""SELECT at,symbol,action,shares,fill_cents,pnl_cents,
                             strategy,reason,quote FROM decisions
                             WHERE action IN ('BUY','SELL','HOLD') ORDER BY rowid"""):
        events[row[0][:10]].append(row)
    held = {}
    reports = {}
    for (day,) in db.execute("SELECT day FROM days WHERE scans > 0 ORDER BY day"):
        trades = []
        stocks = defaultdict(lambda: dict(bought=0, sold=0, gains=0, losses=0, change=0))
        for at, symbol, action, qty, fill, pnl, strategy, reason, raw in events[day]:
            stock = stocks[symbol]
            if action == "BUY":
                stock["bought"] += qty
                held[symbol] = dict(entry=fill, time=at, qty=qty, strategy=strategy,
                                    reason=reason, basis=fill)
            if action in ("BUY", "HOLD"):
                held[symbol]["mark"] = int(Decimal(str(json.loads(raw)["bp"])) * 100)
                continue
            position = held.pop(symbol)
            stock["sold"] += qty
            stock["gains" if pnl > 0 else "losses"] += pnl
            contribution = (fill - position["basis"]) * qty
            stock["change"] += contribution - pnl
            trades.append(trade_row(symbol, position, contribution, at, fill, pnl, reason))

        for symbol, position in held.items():
            contribution = (position["mark"] - position["basis"]) * position["qty"]
            stocks[symbol]["change"] += contribution
            trades.append(trade_row(symbol, position, contribution))
            position["basis"] = position["mark"]

        rows = []
        for symbol, s in stocks.items():
            net = s["gains"] + s["losses"] + s["change"]
            rows.append({"Stock": symbol, "Bought": s["bought"], "Sold": s["sold"],
                         "Open shares": held.get(symbol, {}).get("qty", 0),
                         "Gains ($)": s["gains"]/100, "Losses ($)": s["losses"]/100,
                         "Unrealized change ($)": s["change"]/100, "Day P&L ($)": net/100})
        reports[day] = (sorted(rows, key=lambda r: -r["Day P&L ($)"]), trades)
    return reports


def trade_row(symbol, p, contribution, exit_at=None, fill=None, pnl=None, reason=None):
    return {"Stock": symbol, "Shares": p["qty"], "Entry (ET)": p["time"][:19].replace("T", " "),
            "Buy ($)": p["entry"]/100,
            "Exit (ET)": exit_at[:19].replace("T", " ") if exit_at else "Open",
            "Sell ($)": fill/100 if fill is not None else None,
            "Open bid ($)": None if exit_at else p["mark"]/100,
            "Realized ($)": pnl/100 if pnl is not None else None,
            "Day P&L ($)": contribution/100, "Strategy": p["strategy"],
            "Entry reason": p["reason"], "Exit reason": reason}


def csv_text(rows):
    """Quote formula-like model text when opening CSV files in spreadsheets."""
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(rows[0].keys())
    for row in rows:
        writer.writerow("'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                        else f"{v:.2f}" if isinstance(v, float) else v for v in row.values())
    return buf.getvalue()
