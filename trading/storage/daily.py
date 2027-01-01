"""Reconstruct daily stock contributions from the local whole-position journal."""
import csv
import json
from collections import defaultdict
from decimal import Decimal
from io import StringIO

from trading.portfolio.quantity import SCALE, amount, units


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
                stock["bought"] += units(qty)
                held[symbol] = dict(entry=fill, time=at, qty=qty, strategy=strategy,
                                    reason=reason, basis=amount(fill, qty))
            if action in ("BUY", "HOLD"):
                held[symbol]["mark"] = int(Decimal(str(json.loads(raw)["bp"])) * 100)
                continue
            position = held.pop(symbol)
            stock["sold"] += units(qty)
            stock["gains" if pnl > 0 else "losses"] += pnl
            contribution = amount(fill, qty) - position["basis"]
            stock["change"] += contribution - pnl
            trades.append(trade_row(symbol, position, contribution, at, fill, pnl, reason))

        for symbol, position in held.items():
            mark = amount(position["mark"], position["qty"])
            contribution = mark - position["basis"]
            stocks[symbol]["change"] += contribution
            trades.append(trade_row(symbol, position, contribution))
            position["basis"] = mark

        rows = []
        for symbol, s in stocks.items():
            net = s["gains"] + s["losses"] + s["change"]
            rows.append({"Stock": symbol, "Bought": s["bought"]/SCALE, "Sold": s["sold"]/SCALE,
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


def strategy_results(trades):
    """Count each trade once, including entries with several concurrent triggers."""
    groups = defaultdict(list)
    for trade in trades:
        groups[trade["Strategy"]].append(trade)
    return [{"Entry signals": name, "Closed": sum(t["Realized ($)"] is not None for t in items),
             "Wins": sum((t["Realized ($)"] or 0) > 0 for t in items),
             "Open": sum(t["Realized ($)"] is None for t in items),
             "Day P&L ($)": sum(round(t["Day P&L ($)"] * 100) for t in items) / 100}
            for name, items in sorted(groups.items())]


def csv_text(rows):
    """Quote formula-like model text when opening CSV files in spreadsheets."""
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(rows[0].keys())
    for row in rows:
        writer.writerow("'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                        else f"{v:.6f}" if k in ("Shares", "Bought", "Sold", "Open shares") and isinstance(v, float)
                        else f"{v:.2f}" if isinstance(v, float) else v for k, v in row.items())
    return buf.getvalue()
