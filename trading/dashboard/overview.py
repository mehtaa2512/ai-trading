"""Render portfolio comparisons, fills and agent assessments."""
import json
import sqlite3
import time

import streamlit as st

from trading.config import settings
from trading.dashboard.daily import show_day
from trading.dashboard.learning import show_learning
from trading.portfolio.book import equity
from trading.portfolio.objective import daily_result


LABELS = {"rules": "Rules", "review": "AI entry review", "agents": "Multi-agent"}


def comparison():
    portfolios = {}
    for mode in settings.MODES:
        folder = settings.directory(mode)
        path = folder / "journal.sqlite"
        if not path.exists():
            continue
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT config,book FROM trial").fetchone()
            if row:
                config, book = map(json.loads, row)
                portfolios[mode] = (path, equity(book) - config["capital"])
        finally:
            conn.close()
    return portfolios


@st.fragment(run_every=15)
def overview():
    health = settings.ROOT / "worker.json"
    if health.exists():
        info = json.loads(health.read_text())
        paid = "enabled" if info["paid"] else "off"
        st.caption(f"Worker {info['state']} · {info['model']} · {info['version']} · "
                   f"OpenAI {paid} · Last heartbeat {info['at'][:19]} ET")
        if "learning" in info:
            st.caption(f"Orchestrator · Learning {info['learning']} · "
                       f"Quiet review deferrals since startup {info['deferred_reviews']}")
        if info.get("research_tools"):
            extra = "on" if info.get("fundamentals") else "off"
            st.caption(f"Portfolio C · Read-only research tools on · FMP financials and earnings {extra}")
        if info["state"] != "done" and time.time() - health.stat().st_mtime > 150:
            st.warning("Worker heartbeat overdue. Check the worker before relying on these results.")
        if info.get("screen_error"):
            st.warning(info["screen_error"] + " · Retrying. No new entries without a confirmed list.")
        elif info.get("screening"):
            st.caption("Screening the US stock universe…")
        if info["failures"]:
            st.warning(f"Recent failures {info['failures']} · Cooling down {info['paused']}")
    else:
        st.caption("No worker heartbeat recorded yet.")
    portfolios = comparison()
    if not portfolios:
        st.info("Waiting for the trial worker. See README.md for setup.")
        return
    mode = "rules"
    if len(portfolios) > 1:
        for col, (key, (_, pnl)) in zip(st.columns(len(portfolios)), portfolios.items()):
            col.metric(LABELS[key] + " · trial P&L", f"${pnl/100:,.2f}")
        mode = st.radio("Inspect portfolio", list(portfolios), format_func=LABELS.get,
                        horizontal=True, index=len(portfolios)-1)
    path = portfolios[mode][0]
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    row = db.execute("SELECT config,book FROM trial").fetchone()
    if not row:
        st.info("Waiting for the first scheduled trial.")
        db.close()
        return
    config, book = map(json.loads, row)
    value = equity(book)
    a, b, c, d = st.columns(4)
    if mode == "rules":
        st.caption("Python strategy · " + config.get("rules_strategy", "original"))
    elif mode == "agents":
        st.caption("Portfolio C strategy · " + config.get("agents_strategy", "v8"))
    a.metric("Virtual equity", f"${value/100:,.2f}")
    b.metric("Trial P&L", f"${(value-config['capital'])/100:,.2f}")
    c.metric("Cash", f"${book['cash']/100:,.2f}")
    d.metric("Open positions", len(book["holdings"]))
    last = db.execute("SELECT at FROM decisions ORDER BY rowid DESC LIMIT 1").fetchone()
    st.caption(f"Last scan (New York)  {last[0] if last else 'None'} · Marks use the last valid bid.")
    if (settings.ROOT / "STOP").exists() or book["halted"]:
        st.warning("Entries halted. Exits require a running worker and fresh quotes.")
    st.subheader("Daily report")
    show_day(db, mode, LABELS[mode])
    if mode == "agents":
        show_learning(settings.directory(mode) / "learning.sqlite")
    st.subheader("All sessions")
    results = []
    for r in db.execute("SELECT * FROM days ORDER BY day"):
        requested = r["requested_quotes"] if "requested_quotes" in r.keys() else r["scans"]*50
        score = daily_result(r)
        results.append(dict(session=r["day"], status=r["status"], target=score["target_status"],
                            return_pct=score["return_pct"], scans=f"{r['scans']}/{r['expected']}",
                            coverage=f"{r['valid_quotes']/requested:.1%}" if requested else "—",
                            buys=r["buys"], sells=r["sells"], open=r["open_positions"],
                            realized=None if not r["scans"] else r["realized_cents"]/100,
                            total_pnl=None if not r["scans"] else r["pnl_cents"]/100))
    st.dataframe(results, hide_index=True)
    db.commit()
    if book["holdings"]:
        st.subheader("Positions · prices in cents")
        st.dataframe([dict(symbol=s, **p) for s,p in book["holdings"].items()])
    if mode != "rules":
        st.subheader("Research and model reviews")
        reviews = db.execute("SELECT * FROM assessments WHERE agent != 'daily' ORDER BY rowid DESC LIMIT 20").fetchall()
        if not reviews:
            st.caption("Awaiting the first assessment. Entries require a fresh review.")
        for review in reviews:
            label = f"{review['at']} · {review['agent']} · {review['model']}"
            if review["error"]:
                st.warning(f"{label} · {review['error']}")
                continue
            with st.expander(label):
                result = json.loads(review["result"])
                if review["agent"] in ("research", "tools"):
                    st.json(result)
                else:
                    st.dataframe([dict(symbol=s, **v) for s,v in result.items()], hide_index=True)
                    st.json(json.loads(review["evidence"]), expanded=False)
    for title, query in [
        ("Fills", "SELECT * FROM decisions WHERE action IN ('BUY','SELL')"),
        ("Decision journal", "SELECT * FROM decisions"),
        ("Feed errors", "SELECT * FROM errors")]:
        st.subheader(title)
        rows = [dict(r) for r in db.execute(query + " ORDER BY rowid DESC LIMIT 100")]
        if rows:
            st.dataframe(rows, hide_index=True)
        else:
            st.caption("No records")
    db.close()


def main():
    st.set_page_config(page_title="Trading trial", layout="wide")
    st.caption("ALPACA  /  IEX     •     LOCAL SIMULATION     •     USD")
    st.title("Paper trading trial")
    overview()
