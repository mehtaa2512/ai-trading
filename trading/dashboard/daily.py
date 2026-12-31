"""Select a trading date and inspect simulated profit by stock and trade."""
import streamlit as st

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
    if not r["scans"]:
        if r["status"] == "scheduled":
            st.info("Scheduled session. Stock and trade results will appear after the first scan.")
        else:
            st.warning("No scans were recorded. Profit and loss are unknown for this session.")
        return
    if r["status"] != "finished":
        st.caption("Running totals so far." if r["status"] == "running" else
                   "Incomplete session. Check data coverage before comparing results.")
    if r["open_positions"]:
        st.warning("Open positions use their last valid bid. Missing quotes can leave stale values.")
    stocks, trades = daily_details(db).get(day, ([], []))
    gains = sum(round(s["Gains ($)"]*100) for s in stocks)
    losses = sum(round(s["Losses ($)"]*100) for s in stocks)
    net = r["pnl_cents"]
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
        st.dataframe(rows, hide_index=True, column_config=money)
        st.download_button(f"Download {name} CSV", csv_text(rows),
                           file_name=f"{mode}-{day}-{name}.csv", mime="text/csv", on_click="ignore")
