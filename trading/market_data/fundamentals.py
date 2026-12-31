"""Optional Financial Modeling Prep reads. Never send Alpaca headers to FMP."""
import json
import os
from datetime import date, timedelta
from http.client import HTTPSConnection
from urllib.parse import urlencode


def read(endpoint, params):
    conn = HTTPSConnection("financialmodelingprep.com", timeout=5)
    try:
        query = urlencode(dict(params, apikey=os.environ["FMP_API_KEY"]))
        conn.request("GET", f"/stable/{endpoint}?{query}")
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("FMP unavailable")
        rows = json.loads(response.read(2_000_000))
        if not isinstance(rows, list):
            raise ValueError("Invalid FMP response")
        return rows
    finally:
        conn.close()


def statements(symbol, day):
    rows = read("income-statement", dict(symbol=symbol, period="quarter", limit=4))
    fields = ("date", "filingDate", "reportedCurrency", "revenue", "operatingIncome", "netIncome", "eps")
    # Use only filings available before today. An intraday publication time may be unknown.
    return [{k: row.get(k) for k in fields} for row in rows
            if row.get("symbol") == symbol and row.get("filingDate")
            and date.fromisoformat(row["filingDate"]) < day][:2]


def calendar(day):
    end = day + timedelta(days=7)
    rows = read("earnings-calendar", {"from": day, "to": end})
    return {row["symbol"]: row["date"] for row in rows
            if day <= date.fromisoformat(row["date"]) <= end}
