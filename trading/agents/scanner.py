"""Validate market quotes and mark positions once per minute."""
from datetime import datetime
from decimal import Decimal
from math import ceil


def price_pair(raw, now, opening, config):
    try:
        stamp = datetime.fromisoformat(raw["t"])
        if stamp < opening or not 0 <= (now - stamp).total_seconds() <= config["max_age"]:
            return None
        bid, ask = (Decimal(str(raw[key])) * 100 for key in ("bp", "ap"))
        if 1 <= bid <= ask < 100_000_000 and raw["bs"] > 0 and raw["as"] > 0:
            return int(bid), ceil(ask)
    except (TypeError, KeyError, ValueError, ArithmeticError):
        pass
    return None


class MarketScanner:
    @staticmethod
    def collect(book, raw, now, opening, config):
        minute = int(now.timestamp() // 60)
        if minute <= book.get("minute", -1):
            return None
        if minute != book.get("minute", -1) + 1:
            book["history"].clear()
        for symbol in book["history"].keys() - raw.keys():
            del book["history"][symbol]
        book["minute"] = minute
        quotes = {s: price_pair(raw.get(s), now, opening, config) for s in dict.fromkeys([*raw, *book["holdings"]])}
        for symbol, position in book["holdings"].items():
            if quotes[symbol]:
                position["mark"] = quotes[symbol][0]
        return quotes
