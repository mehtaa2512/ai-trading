"""Build a common, session-specific US equity watchlist. Never place orders."""
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPException

from trading.agents.shadow import MINUTE, RVOL_THRESHOLD, positive, stock_metrics, window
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
    # The daily snapshot may include extended hours or an unfinished minute.
    score = (10 * math.log10(turnover/100_000) + 2 * min(8, abs(movement))
             - (spread or 0) * 0.6)
    burst = None
    minute = snapshot.get("minuteBar") or {}
    if regular and minute:
        try:
            stamp = datetime.fromisoformat(minute["t"])
            if opening <= stamp and MINUTE <= at-stamp < 3*MINUTE:
                burst = round(390 * positive(minute["v"]) / prior["v"], 2)
        except (ValueError, KeyError, TypeError, ArithmeticError):
            pass
    return dict(symbol=symbol, score=round(score, 2), price=round(price, 2), source=source,
                change_pct=round(movement, 2), prior_turnover=round(turnover),
                spread_bps=None if spread is None else round(spread, 2),
                minute_pace=burst, recent_rvol=None, vwap=None, above_vwap=None,
                move=None, news_at=None, reason="liquidity, move and spread")


def intraday(rows, opening, cutoff, price):
    """Compare five completed minutes with the preceding ten. Require contiguous bars."""
    if cutoff-opening < 15*MINUTE:
        return {}
    bars = window(rows, opening, cutoff)
    recent = window(rows, cutoff-15*MINUTE, cutoff)
    result = {}
    if (bars and datetime.fromisoformat(bars[-1]["t"]) == cutoff-MINUTE
            and len(bars) >= .8 * ((cutoff-opening) / MINUTE)):
        vwap = stock_metrics(bars, opening, cutoff, ()).get("vwap")
        if vwap and math.isfinite(vwap):
            result.update(vwap=round(vwap, 4), above_vwap=price > vwap)
    if len(recent) != 15 or any(datetime.fromisoformat(b["t"]) != cutoff-i*MINUTE
                                for i, b in enumerate(reversed(recent), 1)):
        return result
    volumes = [positive(b["v"]) for b in recent]
    closes = [positive(b["c"]) for b in recent]
    result["recent_rvol"] = round(2*sum(volumes[-5:])/sum(volumes[:-5]), 2)
    if closes[-1] > max(closes[:-1]):
        result["move"] = "breakout"
    elif closes[-6] < closes[0] and closes[-1] >= closes[-6]*1.004:
        result["move"] = "recovery"
    return result


def enrich(ranked, opening, at, incumbents):
    cutoff = at.replace(second=0, microsecond=0)
    if cutoff-opening < 15*MINUTE:
        return 0
    # Reserve room beyond the liquid leaders for news and sudden activity.
    leaders = [r["symbol"] for r in ranked[:60]]
    active = sorted(ranked, key=lambda r: r["minute_pace"] or 0, reverse=True)
    bursts = [r["symbol"] for r in active if r["minute_pace"]][:10]
    news = [r["symbol"] for r in ranked if r["recent_news"]]
    names = list(dict.fromkeys([*incumbents, *leaders, *bursts, *news,
                                *(r["symbol"] for r in active)]))[:125]
    # At most 125 x 390 bars fit within the adapter's five 10,000-row pages.
    data = alpaca.minute_bars(names, opening, cutoff)
    for row in ranked:
        if row["symbol"] not in data:
            continue
        try:
            metrics = intraday(data[row["symbol"]], opening, cutoff, row["price"])
        except (ValueError, TypeError, KeyError, ArithmeticError, AttributeError):
            continue
        row.update(metrics)
        bonus = 0
        if (row["recent_rvol"] or 0) >= RVOL_THRESHOLD:
            bonus += min(12, 3 * row["recent_rvol"])
            row["reason"] += ", unusual volume"
        if row["above_vwap"]:
            bonus += 3
            row["reason"] += ", above VWAP"
        if row["move"]:
            bonus += 6 + 4 * bool(row["recent_news"])
            row["reason"] += ", " + row["move"]
        row["score"] = round(row["score"] + bonus, 2)
    return len(names)


def select(snapshots, at, opening, config, mentions=None, *, fractionable=(),
           refresh=False, incumbents=()):
    rows = []
    for symbol, snapshot in snapshots.items():
        try:
            row = candidate(symbol, snapshot, at, opening, config)
        except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
            continue
        if row:
            row["recent_news"] = symbol in mentions if mentions is not None else None
            if row["recent_news"]:
                if isinstance(mentions, dict):
                    row["news_at"] = mentions[symbol].isoformat()
                row["score"] = round(row["score"] + 2, 2)
                row["reason"] += ", news mention"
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
    requested = 0
    if refresh and ranked:
        requested = enrich(ranked, opening, at, incumbents)
        ranked.sort(key=lambda r: (-r["score"], r["symbol"]))
    movers = [r for r in rows if r["source"] != "Prior close"]
    return dict(day=str(opening.date()), as_of=at.isoformat(),
                stage="confirmed" if at >= opening else "preliminary",
                screened=len(snapshots), eligible=len(eligible),
                advancing=sum(r["change_pct"] > 0 for r in movers),
                declining=sum(r["change_pct"] < 0 for r in movers),
                bar_requests=requested, news_available=mentions is not None,
                rvol_coverage=sum(r["recent_rvol"] is not None for r in ranked),
                vwap_coverage=sum(r["vwap"] is not None for r in ranked),
                stocks=ranked if refresh else ranked[:LIMIT])


def discover(opening, config, regular, incumbents=()):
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
        mentions = {}
        for article in articles:
            stamp = datetime.fromisoformat(article["created_at"])
            if timedelta() <= at-stamp <= timedelta(hours=24):
                for symbol in article["symbols"]:
                    mentions[symbol] = max(stamp, mentions.get(symbol, stamp))
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        mentions = None
    at = datetime.now(alpaca.NY)
    if (at >= opening) != regular or at.date() != opening.date():
        raise ValueError("Screen crossed the opening boundary")
    result = select(snapshots, at, opening, config, mentions, fractionable=fractionable,
                    refresh=regular, incumbents=incumbents)
    if regular and result["eligible"] < LIMIT and (incumbents or at-opening < 5*MINUTE):
        raise ValueError("Waiting for opening liquidity")
    if incumbents and result["bar_requests"] and not (result["rvol_coverage"] or result["vwap_coverage"]):
        raise ValueError("No current bars")
    result["stocks"] = [r for i, r in enumerate(result["stocks"])
                        if i < LIMIT or r["symbol"] in incumbents]
    result["universe"] = len(symbols)
    if not result["stocks"]:
        raise ValueError("No eligible stocks")
    return result
