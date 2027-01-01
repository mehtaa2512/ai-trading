"""Shared half-hour selection for A and the opt-in C leadership strategies."""
from math import ceil
from statistics import median

from trading.agents.leader_context import price_context
from trading.agents.risk import EXIT_WINDOW_SECONDS

NAME = "leadership-v1"
AI_VERSION = "v9"
CONTEXT_VERSION = "v9.1"
HYBRID_VERSIONS = (AI_VERSION, CONTEXT_VERSION)
WINDOW = 60
INTERVAL = 30


def score(bids, ask, slip):
    """Reward sustained appreciation across three intervals, after estimated friction."""
    levels = [median(bids[i:i+5]) for i in (0, 20, 40, 55)]
    moves = [y / x - 1 for x, y in zip(levels, levels[1:])]
    entry = ask + ceil(ask * slip / 10000)
    sell = bids[-1] - ceil(bids[-1] * slip / 10000)
    cost = (entry - sell) / entry
    gain = levels[-1] / levels[0] - 1
    if gain <= 3 * cost or median(moves) <= 0 or moves[-1] <= 0 or bids[-1] < levels[-2]:
        return 0
    # Penalize reversals and isolated jumps. No forward return is assumed.
    travel = sum(abs(y - x) for x, y in zip(bids, bids[1:]))
    efficiency = (levels[-1] - levels[0]) / max(1, travel)
    return (median(moves) - cost / 3) * efficiency


def prepare(book, observations, quotes, now, opening, config):
    """Sample every minute. At most one new allocation per half-hour, one per stock."""
    minute = book["minute"]
    state = book.get("leadership")
    if not state or state["date"] != str(now.date()):
        state = book["leadership"] = dict(date=str(now.date()), traded=[], history={})
    if state.get("minute") != minute - 1:
        state["history"].clear()
        state.pop("pending", None)
    state["minute"] = minute
    planned = state.pop("pending", None)
    fresh = {}
    depth = WINDOW + int(config.get("agents_strategy") == CONTEXT_VERSION)
    for symbol, row in observations.items():
        row["signals"] = []
        bid, ask = row["bid"], row["ask"]
        if (ask - bid) * 10000 <= bid * config["max_spread"]:
            fresh[symbol] = (state["history"].get(symbol, []) + [bid])[-depth:]
    state["history"] = fresh
    elapsed = minute - int(opening.timestamp() // 60)
    if not planned and (elapsed + 1) % INTERVAL:
        return
    moves = [median(b[-5:]) / median(b[-30:-25]) - 1 for b in fresh.values() if len(b) >= 30]
    if len(moves) < max(5, len(quotes) / 2) or median(moves) <= 0:
        return
    candidates = {}
    for symbol, bids in fresh.items():
        if len(bids) < WINDOW or symbol in state["traded"] or symbol in book["holdings"]:
            continue
        row = observations[symbol]
        strength = score(bids[-WINDOW:], row["ask"], config["slip"])
        if strength > 0:
            candidates[symbol] = strength
    if planned:
        symbol = planned["symbol"]
        if symbol in candidates:
            row = observations[symbol]
            if abs(row["ask"] - planned["ask"]) * 10000 <= 25 * planned["ask"]:
                row.update(signals=[NAME], strength=planned["strength"])
    elif candidates:
        symbol = max(candidates, key=lambda s: (candidates[s], s))
        state["pending"] = dict(symbol=symbol, ask=observations[symbol]["ask"], at=now.isoformat(),
                                strength=candidates[symbol])


def review_candidate(book, observations, risk, opening, now, closing):
    """Offer the pending pick once. Only prepare() can signal a confirmed entry."""
    state = book["leadership"]
    pick = state.get("pending")
    if not pick:
        return {}
    symbol = pick["symbol"]
    row = observations[symbol]
    blocked, _, entry, _ = risk.authorize(symbol, row["bid"], row["ask"])
    if blocked:
        return {}
    bids = state["history"][symbol]
    gain = median(bids[-5:]) / median(bids[-WINDOW:][:5]) - 1
    candidate = dict(row, signals=[NAME], held=False, entry=None,
                     hour_gain_bps=round(gain * 10000, 2), strength=pick["strength"])
    if risk.config.get("agents_strategy") == CONTEXT_VERSION:
        candidate["leader_context"] = price_context(
            bids, opening, now, closing, entry, risk.config["slip"], EXIT_WINDOW_SECONDS)
    return {symbol: candidate}
