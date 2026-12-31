"""Calculate rolling price signals and momentum."""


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
