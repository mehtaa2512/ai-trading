"""Build a common, session-specific US equity watchlist. Never place orders."""
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPException

from trading.agents.scanner import price_pair
from trading.portfolio.quantity import quantity
from trading.market_data import alpaca

LIMIT = 50
BATCH = 250
COMMON = re.compile(r"\b(common (stock|shares?)|ordinary shares?|depositary shares?)\b", re.I)
EXCLUDE = re.compile(r"\b(ETF|ETN|fund|preferred|warrants?|rights?|units?|acquisition|SPAC)\b", re.I)


def universe(assets):
    return sorted({a["symbol"] for a in assets
                   if a.get("tradable") is True and a.get("status") == "active"
                   and a.get("class") == "us_equity" and a.get("exchange") in ("NASDAQ", "NYSE")
                   and re.fullmatch("[A-Z]{1,5}", a["symbol"])
                   and COMMON.search(a["name"]) and not EXCLUDE.search(a["name"])})


def candidate(symbol, snapshot, at, opening, config):
    """Prior liquidity and current movement. Only fresh regular quotes qualify for trading."""
    today = opening.date()
    regular = at >= opening
    bar = snapshot.get("dailyBar") or snapshot["prevDailyBar"]
    bar_day = datetime.fromisoformat(bar["t"]).astimezone(alpaca.NY).date()
    if bar_day > today:
        return None
    prior = snapshot["prevDailyBar"] if bar_day == today else bar
    previous = datetime.fromisoformat(prior["t"]).astimezone(alpaca.NY).date()
    if not 1 <= (today - previous).days <= 6:
        return None
    close = float(prior["c"])
    turnover = close * int(prior["v"])
    if not (math.isfinite(turnover) and turnover >= 100_000 and close > 0):
        return None
    spread = None
    price = close
    source = "Prior close"
    if regular:
        pair = price_pair(snapshot.get("latestQuote"), at, opening, config)
        if not pair:
            return None
        bid, ask = pair
        spread = (ask-bid)*10000/bid
        if spread > config["max_spread"]:
            return None
        price = ask / 100
        source = "Live ask"
    else:
        trade = snapshot.get("latestTrade")
        if trade:
            stamp = datetime.fromisoformat(trade["t"]).astimezone(alpaca.NY)
            if stamp.date() == today and timedelta() <= at-stamp <= timedelta(minutes=30):
                price = float(trade["p"])
                source = "Premarket trade"
    if not 5 <= price <= 100000:
        return None
    movement = (price/close-1)*100
    if abs(movement) > 25:
        return None
    volume = int(bar["v"]) if bar_day == today else 0
    elapsed = max(1, (at-opening).total_seconds()/60)
    pace = min(5, max(0, volume/prior["v"]*390/elapsed)) if regular else 0
    # Prefer liquidity, tighter spreads and active moves in either direction.
    score = (10 * math.log10(turnover/100_000) + 2 * min(8, abs(movement))
             + 2 * pace - (spread or 0) * 0.6)
    return dict(symbol=symbol, score=round(score, 2), price=round(price, 2), source=source,
                change_pct=round(movement, 2), prior_turnover=round(turnover),
                spread_bps=None if spread is None else round(spread, 2),
                volume_pace=round(pace, 2) if regular else None)


def select(snapshots, at, opening, config, mentions=None, *, fractionable=()):
    rows = []
    for symbol, snapshot in snapshots.items():
        try:
            row = candidate(symbol, snapshot, at, opening, config)
        except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
            continue
        if row:
            row["recent_news"] = symbol in mentions if mentions is not None else None
            if row["recent_news"]:
                row["score"] = round(row["score"] + 2, 2)
            rows.append(row)
    cap = config["capital"] * config["allocation"] // 10000
    eligible = []
    for row in rows:
        cents = round(row["price"]*100)
        row["fractionable"] = row["symbol"] in fractionable
        entry = cents + math.ceil(cents*config["slip"]/10000)
        if quantity(entry, cap, row["fractionable"]):
            eligible.append(row)
    ranked = sorted(eligible, key=lambda r: (-r["score"], r["symbol"]))
    movers = [r for r in rows if r["source"] != "Prior close"]
    return dict(day=str(opening.date()), as_of=at.isoformat(),
                stage="confirmed" if at >= opening else "preliminary",
                screened=len(snapshots), eligible=len(eligible),
                advancing=sum(r["change_pct"] > 0 for r in movers),
                declining=sum(r["change_pct"] < 0 for r in movers),
                stocks=ranked[:LIMIT])


def discover(opening, config, regular):
    assets = alpaca.assets()
    symbols = universe(assets)
    fractionable = {a["symbol"] for a in assets if a.get("fractionable") is True}
    batches = [symbols[i:i+BATCH] for i in range(0, len(symbols), BATCH)]
    snapshots = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for batch, data in zip(batches, pool.map(alpaca.snapshots, batches)):
            snapshots.update({s: data[s] for s in batch if s in data})
    at = datetime.now(alpaca.NY)
    mentions = None
    try:
        # A mention is a small attention signal, never a directional recommendation.
        articles = alpaca.news(at)
        mentions = {s for article in articles
                    if timedelta() <= at-datetime.fromisoformat(article["created_at"]) <= timedelta(hours=24)
                    for s in article["symbols"]}
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        pass
    at = datetime.now(alpaca.NY)
    if (at >= opening) != regular or at.date() != opening.date():
        raise ValueError("Screen crossed the opening boundary")
    result = select(snapshots, at, opening, config, mentions, fractionable=fractionable)
    if regular and at-opening < timedelta(minutes=5) and result["eligible"] < LIMIT:
        raise ValueError("Waiting for opening liquidity")
    result["universe"] = len(symbols)
    if not result["stocks"]:
        raise ValueError("No eligible stocks")
    return result
