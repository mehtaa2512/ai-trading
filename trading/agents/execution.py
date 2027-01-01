"""Simulate approved fills and update cash and holdings."""
from math import ceil

from trading.portfolio.quantity import amount


class ExecutionAgent:
    def __init__(self, risk, now):
        self.risk, self.now = risk, now

    def sell(self, s, bid, reason):
        book, c = self.risk.book, self.risk.config
        p = book["holdings"].pop(s)
        fill = max(0, bid - ceil(bid * c["slip"] / 10000))
        proceeds = amount(fill, p["qty"])
        pnl = proceeds - amount(p["entry"], p["qty"])
        book["cash"] += proceeds
        book["realized"] += pnl
        self.risk.shutdown()
        return s, "SELL", reason, p["strategy"], p["qty"], fill, pnl

    def buy(self, s, observation, strategy):
        book, c = self.risk.book, self.risk.config
        bid, ask = observation["bid"], observation["ask"]
        reason, qty, entry, stop = self.risk.authorize(s, bid, ask)
        if reason:
            return s, "REJECT", reason, strategy, 0, 0, 0
        book["cash"] -= amount(entry, qty)
        book["entries"] += 1
        book["holdings"][s] = dict(
            entry=entry, mark=bid, qty=qty, stop=stop, strategy=strategy,
            target=entry + ceil(entry * c["target"]/10000), date=str(self.now.date()))
        return s, "BUY", "approved", strategy, qty, entry, 0
