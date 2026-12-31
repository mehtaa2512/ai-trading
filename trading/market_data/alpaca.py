"""Read-only market requests. Never follow redirects with credentials."""
import json
import os
from datetime import datetime, timedelta
from http.client import HTTPSConnection
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
SYMBOLS = """AAPL MSFT NVDA AMZN META GOOGL TSLA AMD INTC NFLX
AVGO QCOM CSCO ADBE AMAT MU TXN ORCL IBM CRM
JPM BAC WFC GS MS C V MA AXP SCHW
WMT COST HD LOW KO PEP MCD SBUX NKE DIS
XOM CVX CAT GE BA UNH JNJ PFE MRK ABBV""".split()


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


def quotes():
    return read("data.alpaca.markets", "/v2/stocks/quotes/latest",
                symbols=",".join(SYMBOLS), feed="iex")["quotes"]


def calendar(today):
    rows = read("paper-api.alpaca.markets", "/v2/calendar",
                start=today, end=today + timedelta(days=30))
    return [(datetime.fromisoformat(row["date"] + "T" + row["open"]).replace(tzinfo=NY),
             datetime.fromisoformat(row["date"] + "T" + row["close"]).replace(tzinfo=NY))
            for row in rows]


def news(at):
    return read("data.alpaca.markets", "/v1beta1/news", symbols=",".join(SYMBOLS),
                start=(at - timedelta(hours=24)).isoformat(), end=at.isoformat(),
                limit=50, sort="desc")["news"]
