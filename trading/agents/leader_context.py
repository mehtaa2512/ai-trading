"""Point-in-time evidence for the optional Portfolio C v9.1 entry review."""
from datetime import datetime
from math import ceil, isfinite

from trading.agents.universe import intraday
from trading.market_data import alpaca


def bps(price, reference):
    return round(10000 * (price / reference - 1), 2)


def price_context(bids, opening, now, closing, entry, slip, exit_seconds):
    """Use consecutive bids. A 60-minute difference needs 61 observations."""
    bid = bids[-1]
    recent = bids[-16:]
    peak = max(recent)
    # Use the most recent high and the lowest price *after* that high.
    since_peak = recent[::-1].index(peak)
    low = min(recent[-since_peak-1:])
    # Simulated sell proceeds per share are floor(bid * (1 - slip/10000)).
    breakeven = ceil(entry * 10000 / (10000 - slip))
    seconds_left = int((closing-now).total_seconds())
    return dict(
        session_open=opening.isoformat(),
        bid_change_bps={str(n): bps(bid, bids[-1-n]) if len(bids) > n else None
                        for n in (5, 15, 30, 60)},
        previous_5m_bps=bps(bids[-6], bids[-11]),
        minutes_since_15m_high=since_peak,
        from_high_bps=bps(bid, peak),
        trough_after_high_bps=bps(low, peak),
        rebound_from_trough_bps=bps(bid, low),
        entry_cents=entry, breakeven_bid_cents=breakeven,
        bid_rise_to_even_bps=bps(breakeven, bid),
        minutes_to_close=round(seconds_left/60, 2),
        minutes_to_exit_window=round(max(0, seconds_left-exit_seconds)/60, 2))


def add_bars(evidence, at):
    """Run on the review thread. Keep unavailable metrics distinct from zero."""
    symbol, = evidence
    row = evidence[symbol]
    context = row["leader_context"]
    opening = datetime.fromisoformat(context["session_open"])
    cutoff = at.replace(second=0, microsecond=0)
    if opening.date() != at.date() or cutoff <= opening:
        raise ValueError("Invalid leadership session")
    rows = alpaca.minute_bars([symbol], opening, cutoff)[symbol]
    metrics = intraday(rows, opening, cutoff, row["bid"]/100)
    vwap = metrics.get("vwap")
    rvol = metrics.get("recent_rvol")
    if rvol is not None and not isfinite(rvol):
        raise ValueError("Invalid relative volume")
    context.update(bars_before=cutoff.isoformat(), recent_rvol=rvol,
                   session_vwap_cents=round(vwap*100, 2) if vwap else None,
                   bid_vs_vwap_bps=bps(row["bid"], vwap*100) if vwap else None,
                   bar_pattern=metrics.get("move"))
