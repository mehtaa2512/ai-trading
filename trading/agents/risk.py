"""Enforce position sizing, entry limits and mandatory exits."""
from math import ceil

from trading.portfolio.book import equity
from trading.portfolio.quantity import amount, quantity


EXIT_WINDOW_SECONDS = 15 * 60


def size(book, config, entry, stop, value, fractional=False):
    risk = entry - stop + ceil(stop * config["slip"] / 10000)
    budget = min(book["cash"], value * config["allocation"] // 10000)
    return quantity(entry, budget, fractional, risk, value * config["risk"] // 10000)


class RiskAgent:
    def __init__(self, book, config, paused, closing, quotes, fractionable=()):
        self.fractionable = fractionable
        self.book, self.config = book, config
        self.floor = book["start"] * (10000 - config["daily_loss"]) // 10000
        self.paused, self.closing = paused, closing
        self.missing = any(not quotes[s] for s in book["holdings"])

    def shutdown(self):
        if equity(self.book) <= self.floor:
            self.book["halted"] = True
        return ("emergency stop" if self.paused else "daily loss" if self.book["halted"]
                else "closing window" if self.closing else "")

    def exit_reason(self, position, bid, now):
        return (self.shutdown() or
                ("overnight recovery" if position["date"] != str(now.date()) else
                 "stop" if bid <= position["stop"] else
                 "target" if bid >= position["target"] else ""))

    def trailing_exit(self, position, bid):
        """Arm at +50 bps net of simulated sell slippage, trail peak by 25 bps."""
        sell = bid - ceil(bid * self.config["slip"] / 10000)
        high = position["peak_sell"] = max(position.get("peak_sell", position["entry"]), sell)
        if high * 10000 >= position["entry"] * 10050 and sell * 10000 <= high * 9975:
            return "trailing stop"
        return ""

    def authorize(self, s, bid, ask, *, preview=False):
        book, c = self.book, self.config
        entry = ask + ceil(ask * c["slip"] / 10000)
        stop = entry - ceil(entry * c["stop"] / 10000)
        qty = size(book, c, entry, stop, equity(book), s in self.fractionable)
        reason = self.shutdown() or (
            "missing position quote" if self.missing else
            "already held" if s in book["holdings"] else
            "position limit" if not preview and len(book["holdings"]) >= c["positions"] else
            "entry limit" if book["entries"] >= c["entries"] else
            "spread" if (ask-bid)*10000 > bid*c["max_spread"] else
            "daily budget" if equity(book) - (amount(entry, qty) - amount(bid, qty)) <= self.floor else
            "insufficient budget" if qty <= 0 or stop <= 0 else "")
        return reason, qty, entry, stop
