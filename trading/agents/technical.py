"""Calculate rolling price signals and momentum."""
from math import ceil
from statistics import median


def signals(prices):
    # One midpoint sample per consecutive minute.
    if len(prices) < 16:
        return []
    hits = []
    if prices[-1] > max(prices[:-1]):
        hits.append("15m breakout")
    if prices[-1] >= prices[-6] * 1.004:
        hits.append("5m momentum")
    if (sum(prices[-6:-1]) * 3 <= sum(prices[:-1])
            and sum(prices[-5:]) * 3 > sum(prices[1:])):
        hits.append("5/15 SMA crossover")
    return hits


class TechnicalAgent:
    @staticmethod
    def analyze(book, quotes):
        observations = {}
        for s, pair in quotes.items():
            if not pair:
                book["history"].pop(s, None)
                continue
            bid, ask = pair
            prices = (book["history"].get(s, []) + [(bid + ask)/2])[-16:]
            book["history"][s] = prices
            change = prices[-1]/prices[-6] - 1 if len(prices) >= 6 else 0
            observations[s] = dict(bid=bid, ask=ask, signals=signals(prices),
                                   change_bps=round(change * 10000, 4))
        return observations


def research_context(book, observations, shortlist, config):
    """Add contemporaneous evidence for C without changing the technical triggers."""
    moves = [o["change_bps"] for s, o in observations.items() if len(book["history"][s]) >= 6]
    benchmark = median(moves) if len(moves) >= 5 else None
    for symbol, row in shortlist.items():
        prices = book["history"][symbol]
        bid, ask = row["bid"], row["ask"]
        entry = ask + ceil(ask * config["slip"] / 10000)
        exit_bid = bid - ceil(bid * config["slip"] / 10000)
        row["cost_bps"] = round((entry - exit_bid) * 10000 / entry, 2)
        if len(prices) >= 6:
            row["up_steps"] = sum(b > a for a, b in zip(prices[-6:-1], prices[-5:]))
            if benchmark is not None:
                row["relative_5m_bps"] = round(row["change_bps"] - benchmark, 2)
        if len(prices) == 16:
            row["prior_10m_bps"] = round(10000 * (prices[-6] / prices[0] - 1), 2)
