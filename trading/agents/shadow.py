"""Experimental entry filters. Never used by the order or review pipeline."""
import math
from datetime import datetime, timedelta

from trading.market_data import alpaca

MINUTE = timedelta(minutes=1)
BENCHMARKS = ("SPY", "QQQ")
RVOL_THRESHOLD = 1.5


def positive(value):
    if not math.isfinite(value) or value <= 0:
        raise ValueError("Invalid bar")
    return value


def window(rows, start, end):
    selected = {}
    for bar in rows:
        stamp = datetime.fromisoformat(bar["t"]).astimezone(alpaca.NY)
        if start <= stamp < end:
            selected[stamp] = bar
    if not selected or min(selected) >= start+5*MINUTE or max(selected) < end-3*MINUTE:
        return []
    return [selected[t] for t in sorted(selected)]


def trend(opening, cutoff):
    data = alpaca.minute_bars(BENCHMARKS, opening, cutoff)
    moves = {}
    for name in BENCHMARKS:
        bars = window(data[name], opening, cutoff)
        if bars:
            moves[name] = 100*(positive(bars[-1]["c"])/positive(bars[0]["o"])-1)
    return moves


def stock_metrics(rows, opening, cutoff, previous):
    bars = window(rows, opening, cutoff)
    if not bars:
        return {}
    volume = sum(positive(b["v"]) for b in bars)
    result = {}
    try:
        result["vwap"] = sum(positive(b["vw"])*b["v"] for b in bars)/volume
    except (ValueError, KeyError, TypeError):
        pass
    if len(previous) == 5:
        totals = []
        for start in previous:
            prior = window(rows, start, start+(cutoff-opening))
            if not prior:
                return result
            totals.append(sum(positive(b["v"]) for b in prior))
        result["rvol"] = volume*5/sum(totals)
    return result


def evaluate(opening, cutoff, symbols):
    """One shared benchmark read per entry minute. Preserve independent partial results."""
    try:
        market = trend(opening, cutoff)
    except Exception:
        market = {}
    try:
        sessions = alpaca.calendar(opening.date()-timedelta(days=20))
        previous = sorted(a for a, b in sessions if a < opening and b-a >= cutoff-opening)[-5:]
    except Exception:
        previous = []
    results = {}
    for symbol in symbols:
        metrics = results[symbol] = market.copy()
        try:
            start = previous[0] if len(previous) == 5 else opening
            rows = alpaca.minute_bars([symbol], start, cutoff)
            metrics.update(stock_metrics(rows[symbol], opening, cutoff, previous))
        except Exception:
            continue
    return results
