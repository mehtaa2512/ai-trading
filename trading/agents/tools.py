"""Bounded read-only research dispatch for a single multi-agent paper review."""
import json
import math
import re
from datetime import datetime, timedelta
from threading import local
from time import monotonic

from trading.market_data import alpaca, fundamentals

SECTORS = ("XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY")
MARKET = ("SPY", "QQQ")
DESCRIPTIONS = {
    "get_company_news": "Recent company headlines and brief summaries for one ticker.",
    "get_historical_prices": "Five prior completed IEX daily bars in USD for one ticker.",
    "get_financial_statements": "Two previously filed quarterly income statements for one ticker.",
    "get_earnings_calendar": "Scheduled earnings date over the next seven days for one ticker.",
    "get_market_sentiment": "SPY and QQQ price changes as market proxies, not news sentiment.",
    "get_sector_performance": "Eleven sector ETF moves versus previous closes.",
    "get_portfolio_context": "Local simulated holdings, exposure, cash and remaining entry capacity.",
}
OPTIONAL = {"get_earnings_calendar", "get_financial_statements"}
BY_SYMBOL = OPTIONAL | {"get_company_news", "get_historical_prices"}
MAX_CALLS = 4


def definitions(symbols, fmp):
    tools = []
    for name, description in DESCRIPTIONS.items():
        if name in OPTIONAL and not fmp:
            continue
        props = {"symbol": {"type": "string", "enum": list(symbols)}} if name in BY_SYMBOL else {}
        spec = dict(type="object", properties=props, required=list(props), additionalProperties=False)
        tools.append(dict(type="function", function=dict(name=name, description=description, parameters=spec)))
    return tools


def prior_bars(symbol, at):
    data = alpaca.read("data.alpaca.markets", "/v2/stocks/bars", symbols=symbol,
                       timeframe="1Day", feed="iex", sort="desc", limit=5,
                       start=at.date()-timedelta(days=20), end=at.date()-timedelta(days=1))
    return [{k: row[k] for k in ("t", "o", "h", "l", "c", "v")}
            for row in data["bars"].get(symbol, [])
            if datetime.fromisoformat(row["t"]).astimezone(alpaca.NY).date() < at.date()][:5]


def company_news(symbol, at):
    items = []
    for row in alpaca.news(at, [symbol]):
        timestamp = row["created_at"]
        updated = row.get("updated_at") or timestamp
        if (symbol in row["symbols"] and timedelta() <= at-datetime.fromisoformat(timestamp)
                <= timedelta(hours=24) and datetime.fromisoformat(updated) <= at):
            items.append(dict(time=timestamp, source=row["source"][:45], title=row["headline"][:160],
                              summary=(row.get("summary") or "")[:160]))
        if len(items) == 3:
            break
    return items


def benchmark_moves(data, symbols, at):
    moves = {}
    for symbol in symbols:
        try:
            row = data[symbol]
            trade, prior = row["latestTrade"], row["prevDailyBar"]
            stamp = datetime.fromisoformat(trade["t"]).astimezone(alpaca.NY)
            prior_day = datetime.fromisoformat(prior["t"]).astimezone(alpaca.NY).date()
            if (stamp.date() != at.date() or not 0 <= (at-stamp).total_seconds() <= 300
                    or not 1 <= (at.date()-prior_day).days <= 6):
                continue
            pct = (trade["p"]/prior["c"]-1)*100
            if math.isfinite(pct):
                moves[symbol] = round(pct, 3)
        except (KeyError, TypeError, ArithmeticError, ValueError):
            continue
    return moves


class ResearchTools:
    """One bounded round. No arbitrary URLs, database queries, filesystem or broker actions."""
    def __init__(self, fmp=False):
        self.fmp = fmp
        self.cache = {}
        self.metrics = local()

    def cached(self, key, ttl, fetch):
        now = monotonic()
        if key not in self.cache or self.cache[key][0] <= now:
            self.cache = {k: v for k, v in self.cache.items() if v[0] > now}
            self.metrics.source = "FMP" if key[0] in OPTIONAL else "Alpaca"
            self.cache[key] = (now + ttl, fetch())
        else:
            self.metrics.source = "cache"
        return self.cache[key][1]

    def read(self, name, symbol, at, portfolio):
        day = at.date()
        if name == "get_company_news":
            return self.cached((name, symbol, day), 120, lambda: company_news(symbol, at))
        if name == "get_historical_prices":
            return self.cached((name, symbol, day), 86400, lambda: prior_bars(symbol, at))
        if name == "get_financial_statements" and self.fmp:
            return self.cached((name, symbol, day), 86400, lambda: fundamentals.statements(symbol, day))
        if name == "get_earnings_calendar" and self.fmp:
            dates = self.cached((name, day), 3600, lambda: fundamentals.calendar(day))
            return dates.get(symbol)
        if name in ("get_market_sentiment", "get_sector_performance"):
            records = self.cached(("benchmarks", day), 60, lambda: alpaca.snapshots(MARKET + SECTORS))
            return benchmark_moves(records, MARKET if name == "get_market_sentiment" else SECTORS,
                                   datetime.now(alpaca.NY))
        if name == "get_portfolio_context":
            return portfolio
        raise ValueError("Unknown tool")

    def execute(self, calls, symbols, at, portfolio):
        if not isinstance(calls, list) or not 1 <= len(calls) <= MAX_CALLS:
            raise ValueError("Invalid tool batch")
        allowed = {t["function"]["name"] for t in definitions(symbols, self.fmp)}
        requests = []
        for call in calls:
            if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
                raise ValueError("Malformed tool request")
            fn = call["function"]
            name, args = fn.get("name"), fn.get("arguments")
            if not isinstance(name, str) or name not in allowed or not isinstance(args, dict):
                raise ValueError("Invalid tool")
            if set(args) != ({"symbol"} if name in BY_SYMBOL else set()):
                raise ValueError("Unexpected arguments")
            symbol = args.get("symbol")
            if name in BY_SYMBOL and (not isinstance(symbol, str) or symbol not in symbols
                                      or not re.fullmatch("[A-Z]{1,5}", symbol)):
                raise ValueError("Ticker outside review")
            if (name, symbol) not in requests:
                requests.append((name, symbol))
        trace = []
        deadline = monotonic() + 25
        for name, symbol in requests:
            started = monotonic()
            self.metrics.source = "skipped"
            result = None
            try:
                if monotonic() >= deadline:
                    raise TimeoutError
                if name == "get_portfolio_context":
                    self.metrics.source = "local"
                result = self.read(name, symbol, at, portfolio)
                if len(json.dumps(result, allow_nan=False, ensure_ascii=False).encode()) > 1800:
                    raise ValueError("Tool response too large")
                status = "ok" if result else "no_data"
            except Exception:
                result, status = None, "unavailable"
            trace.append(dict(name=name, symbol=symbol, status=status, data=result,
                              source=self.metrics.source, elapsed_ms=round((monotonic()-started)*1000)))
        return trace
