"""One market snapshot shared by all portfolios, including any carried holdings."""
import json
from http.client import HTTPException

from trading.market_data import alpaca


def record_error(databases, at, message):
    for db in databases.values():
        with db:
            db.execute("INSERT INTO errors VALUES(?,?)", (at.isoformat(), message))


def selection(watchlist, databases, at, opening):
    previous = watchlist.error
    selected = watchlist.update(at, opening)
    if watchlist.error and watchlist.error != previous:
        record_error(databases, at, watchlist.error)
    return selected


def carried(databases):
    return {s for db in databases.values()
            for s in json.loads(db.execute("SELECT book FROM trial").fetchone()[0])["holdings"]}


def snapshot(databases, requested, clock):
    try:
        raw = alpaca.quotes(requested)
        if not isinstance(raw, dict):
            raise ValueError("Invalid response")
        return raw
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        message = str(error) if type(error) is OSError else type(error).__name__
        record_error(databases, clock(), message)
        return None
