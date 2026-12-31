"""Daily and trial-wide research reporting for Portfolio C."""
import streamlit as st

from trading.storage.daily import csv_text
from trading.storage.tool_usage import usage


def show_tools(db, day):
    st.markdown("#### Research tool usage")
    all_days = st.checkbox("Include all trading dates", key="tools_all_days")
    report = usage(db, None if all_days else day)
    calls = report["calls"]
    st.caption(f"{report['reviews']} completed review attempts · {report['failed']} failed · "
               f"{len(calls)} tool calls · {report['fmp']} FMP fetch attempts")
    if not calls:
        st.caption("No tool calls recorded for this period.")
        return
    st.dataframe(report["summary"], hide_index=True)
    st.caption("Calls count validated requests after deduplication. OK means data was returned. "
               "Buys match the approving review and ticker. Market-wide tools cover the whole review. "
               "P&L includes closed simulated trades by entry review date. Tools overlap, so rows "
               "cannot be added or used to infer a tool caused a profit.")
    with st.expander("Tool calls and decisions"):
        st.dataframe(calls, hide_index=True)
        st.download_button("Download tool calls CSV", csv_text(calls),
                           file_name=f"tool-calls-{'trial' if all_days else day}.csv",
                           mime="text/csv", on_click="ignore")
