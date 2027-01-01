"""Select a trading date and inspect simulated profit by stock and trade."""
import json
import sqlite3
from contextlib import closing

from trading.config import settings
from trading.portfolio.objective import TARGET_PERCENT, daily_result

import streamlit as st

from trading.dashboard.tool_usage import show_tools
from trading.storage.shadow import comparison
from trading.storage.watchlists import load
from trading.storage.daily import csv_text, daily_details


def show_day(db, mode, label):
    days = list(db.execute("SELECT * FROM days ORDER BY day DESC"))
    if not days:
        return
    default = next((i for i, r in enumerate(days) if r["status"] != "scheduled"), len(days)-1)
    by_date = {r["day"]: r for r in days}
    day = st.selectbox("Trading date · New York", list(by_date), index=default,
                       format_func=lambda d: f"{d} · {by_date[d]['status']}")
    r = by_date[day]
    st.caption(f"Daily pass threshold · {TARGET_PERCENT}% net gain on opening equity. "
               "Only completed sessions with no open positions are scored.")
    screen = load(settings.ROOT, day, "confirmed") or load(settings.ROOT, day, "preliminary")
    if screen:
        movers = f"{screen['advancing']} up · {screen['declining']} down"
        with st.expander(f"Daily watchlist · {screen['stage']} · {len(screen['stocks'])} stocks"):
            st.caption(f"{screen['as_of'][:19]} ET · {screen['screened']:,} snapshots · "
                       f"{screen['eligible']} eligible · {movers} in liquid sample before price cap")
            st.caption("Rank reflects liquidity, absolute price movement, volume pace, news mentions and spread. "
                       "Selection alone never triggers a purchase.")
            st.dataframe(screen["stocks"], hide_index=True)
            st.download_button("Download watchlist CSV", csv_text(screen["stocks"]),
                               file_name=f"{day}-{screen['stage']}.csv", mime="text/csv",
                               on_click="ignore")
    elif r["status"] == "scheduled":
        st.caption("Daily stock selection starts 90 minutes before the open.")

    if mode == "agents":
        show_tools(db, day)

    budget = settings.ROOT.parent / "review-budget.sqlite"
    if mode == "agents" and budget.exists():
        with closing(sqlite3.connect(f"file:{budget}?mode=ro", uri=True)) as ledger:
            if ledger.execute("SELECT 1 FROM sqlite_master WHERE name='charges'").fetchone():
                total, inputs, outputs = ledger.execute(
                    "SELECT SUM(reserved), SUM(input_tokens), SUM(output_tokens) FROM charges WHERE day=?",
                    (day,)).fetchone()
                if total:
                    st.caption(f"OpenAI reservations ${total/100:.2f} of $1.00 · "
                               f"Reported tokens {inputs or 0} in / {outputs or 0} out · "
                               "Reservations are separate from trading P&L.")
    if not r["scans"]:
        if r["status"] == "scheduled":
            st.info("Scheduled session. Stock and trade results will appear after the first scan.")
        else:
            st.warning("No scans were recorded. Profit and loss are unknown for this session.")
        return
    evaluation = db.execute("""SELECT model,result,error FROM assessments
        WHERE agent='daily' AND json_extract(evidence,'$.date')=? ORDER BY rowid DESC LIMIT 1""",
                            (day,)).fetchone()
    if evaluation:
        st.markdown("**After-close review · AI commentary**")
        if evaluation["error"]:
            st.warning("Daily review unavailable. Recorded financial results are unaffected.")
        else:
            st.caption(evaluation["model"])
            for field, text in json.loads(evaluation["result"]).items():
                st.text(f"{field.replace('_', ' ').capitalize()} — {text}")
    if r["status"] != "finished":
        st.caption("Running totals so far." if r["status"] == "running" else
                   "Incomplete session. Check data coverage before comparing results.")
    if r["open_positions"]:
        st.warning("Open positions use their last valid bid. Missing quotes can leave stale values.")
    stocks, trades = daily_details(db).get(day, ([], []))
    gains = sum(round(s["Gains ($)"]*100) for s in stocks)
    losses = sum(round(s["Losses ($)"]*100) for s in stocks)
    net = r["pnl_cents"]
    score = daily_result(r)
    if score["target_cents"] is not None:
        st.caption(f"Day return {score['return_pct']:+.3f}% · Required profit "
                   f"USD {score['target_cents']/100:,.2f} · {score['target_status'].upper()}")
    if (gains + losses != r["realized_cents"] or
            sum(round(s["Day P&L ($)"]*100) for s in stocks) != net):
        st.error("Trade details do not reconcile with the recorded daily total. Check the journal.")
        return
    st.caption(f"{label} · {day} · Equity from ${(r['equity_cents']-net)/100:,.2f} "
               f"to ${r['equity_cents']/100:,.2f} · {r['sells']} closed trades")
    for col, title, cents in zip(st.columns(4),
            ["Closed gains", "Closed losses", "Unrealized change", "Day P&L"],
            [gains, losses, net-gains-losses, net]):
        col.metric(title, f"{'-' if cents < 0 else ''}${abs(cents)/100:,.2f}")
    if not stocks:
        st.info("No trades or open positions for this session.")
        return
    st.caption("Day P&L includes the change in open profits or losses since the previous session.")
    for name, title, rows in [("stocks", "Profit and loss by stock", stocks),
                              ("trades", "Individual trades · New York time", trades)]:
        st.markdown(f"**{title}**")
        money = {key: st.column_config.NumberColumn(format="%.2f")
                 for key in rows[0] if "($)" in key}
        for key in ("Shares", "Bought", "Sold", "Open shares"):
            if key in rows[0]:
                money[key] = st.column_config.NumberColumn(format="%.6f")
        st.dataframe(rows, hide_index=True, column_config=money)
        st.download_button(f"Download {name} CSV", csv_text(rows),
                           file_name=f"{mode}-{day}-{name}.csv", mime="text/csv", on_click="ignore")

    summary, entries = comparison(db, day)
    if entries:
        with st.expander("Shadow signals · experimental entry filters"):
            st.caption("Entries qualify with relative volume ≥ 1.5× the average at this time over five prior "
                       "sessions, entry midpoint above session VWAP, and both SPY and QQQ up from the open. "
                       "Uses completed IEX minutes before each purchase. All three requires full data.")
            st.dataframe(summary, hide_index=True)
            st.caption("P&L change removes skipped closed trades from the original entries. Positive "
                       "means avoided net losses. Unknown entries stay in. No replacement trades, "
                       "capital reuse or changes to actual decisions. Rows overlap.")
            st.dataframe(entries, hide_index=True)
            st.download_button("Download shadow signals CSV", csv_text(entries),
                               file_name=f"{mode}-{day}-shadow.csv", mime="text/csv", on_click="ignore")
