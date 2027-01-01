"""Preserve the original 15-minute rejection export."""
from trading.storage.postmortem import signal_outcomes


def rejected_signals(db, day, *, outcomes=None):
    if outcomes is None:
        outcomes = signal_outcomes(db, day)
    return [{"Time ET": r["Time ET"], "Stock": r["Stock"], "Reason": r["Reason"],
             "Entry cents": r["Entry cents"], "Sell cents +15m": r["Sell cents"],
             "Status": "observed" if r["Return %"] is not None else r["Outcome"].lower(),
             "Return %": r["Return %"]}
            for r in outcomes if r["Action"] == "REJECT" and r["Minutes"] == 15]
