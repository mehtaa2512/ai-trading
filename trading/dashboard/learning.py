"""Read-only view of Portfolio C proposals and their later evidence."""
import json
import sqlite3
from contextlib import closing

import streamlit as st

from trading.agents.learning import RULES
from trading.storage.learning import lessons


def show_learning(path):
    if not path.exists():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        records = lessons(db)
    st.subheader("Learning agent · Portfolio C")
    if not records:
        st.caption("Waiting for the first closed session.")
        return
    st.caption("Research only. Screens keep recorded sizes and exits with no replacement trades. "
               "Archived and incomplete days never qualify for approval. Trading rules stay unchanged.")
    rows = []
    for r in reversed(records):
        facts, check = r["facts"], r["validation"]
        versions, _ = json.loads(r["setup"])
        rows.append({"Day": r["day"], "Source": r["source"], "Coverage": facts["status"],
                     "Model": ", ".join(v[0] for v in versions) or "Unknown",
                     "P&L USD": facts["net"]/100, "Trades": facts["closed"], "Wins": facts["wins"],
                     "Proposal": r["proposal"].get("rule"), "Later sessions": check.get("days", 0),
                     "Status": r["decision"] or r["error"] or check["state"]})
    st.dataframe(rows, hide_index=True)
    by_day = {r["day"]: r for r in records}
    day = st.selectbox("Inspect a learning session", list(reversed(by_day)))
    r = by_day[day]
    if r["error"]:
        st.warning(f"Learning review unavailable · {r['error']} · {r['attempts']} attempts")
    else:
        proposal = r["proposal"]
        st.write(RULES.get(proposal["rule"], "Observe only"))
        st.text(proposal["rationale"])
        st.text(proposal["limitation"])
    with st.expander("Historical checks and independent validation"):
        st.caption("All amounts below are cents. Results on the proposal date are exploratory.")
        st.dataframe([dict(rule=k, **stats) for k, stats in r["facts"]["screens"].items()],
                     hide_index=True)
        if r["replays"]:
            st.caption("Later archived dates using the same setup. Excluded from approval.")
            st.dataframe(r["replays"], hide_index=True)
        st.write("Later complete trial sessions")
        st.json(r["validation"])
        if r["decision"] is None and r["validation"]["state"] == "awaiting review":
            st.caption("Approval records permission for further offline research only.")
            st.code(f".venv/bin/python -m trading.learn approve {day}")
