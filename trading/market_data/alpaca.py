"""Read-only market requests. Never follow redirects with credentials."""
import json
import os
from datetime import datetime, timedelta
from http.client import HTTPSConnection
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def read(host, path, **params):
    headers = {k: os.environ[k] for k in ("APCA_API_KEY_ID", "APCA_API_SECRET_KEY")}
    conn = HTTPSConnection(host, timeout=10)
    try:
        conn.request("GET", path + "?" + urlencode(params),
                     headers={k.replace("_", "-"): v for k, v in headers.items()})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"{host} HTTP {response.status}")
        return json.load(response)
    finally:
        conn.close()


def quotes(symbols):
    return read("data.alpaca.markets", "/v2/stocks/quotes/latest",
                symbols=",".join(symbols), feed="iex")["quotes"]


def calendar(today):
    rows = read("paper-api.alpaca.markets", "/v2/calendar",
                start=today, end=today + timedelta(days=30))
    return [(datetime.fromisoformat(row["date"] + "T" + row["open"]).replace(tzinfo=NY),
             datetime.fromisoformat(row["date"] + "T" + row["close"]).replace(tzinfo=NY))
            for row in rows]


def news(at, symbols=()):
    filters = {"symbols": ",".join(symbols)} if symbols else {}
    return read("data.alpaca.markets", "/v1beta1/news", **filters,
                start=(at - timedelta(hours=24)).isoformat(), end=at.isoformat(),
                limit=50, sort="desc")["news"]


def assets():
    return read("paper-api.alpaca.markets", "/v2/assets",
                asset_class="us_equity", status="active")


def snapshots(symbols):
    return read("data.alpaca.markets", "/v2/stocks/snapshots",
                symbols=",".join(symbols), feed="iex")


def minute_bars(symbols, start, cutoff):
    """IEX minute bars before the entry minute, including all pages."""
    params = dict(symbols=",".join(symbols), timeframe="1Min", feed="iex",
                  start=start.isoformat(), end=(cutoff-timedelta(seconds=1)).isoformat(),
                  adjustment="raw", limit=10000)
    result = {s: [] for s in symbols}
    for _ in range(5):
        page = read("data.alpaca.markets", "/v2/stocks/bars", **params)
        for symbol, rows in page["bars"].items():
            result[symbol].extend(rows)
        token = page.get("next_page_token")
        if not token:
            return result
        params["page_token"] = token
    raise ValueError("Incomplete minute history")
