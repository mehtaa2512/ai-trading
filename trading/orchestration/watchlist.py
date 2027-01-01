"""One rotating watchlist per New York session, independent of the model threads."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from trading.agents.leadership import INTERVAL, WINDOW
from trading.agents.universe import LIMIT, discover
from trading.storage.watchlists import load, revisions, save

MINUTE = timedelta(minutes=1)
REFRESH = 15 * MINUTE
MAX_CHANGES = 5


def activate(result, current, at, opening):
    """Reserve half the opening list and protect additions through an hourly confirmation."""
    ranked = result["stocks"]
    fresh = {row["symbol"]: row for row in ranked}
    if not ranked or len(fresh) != len(ranked):
        raise ValueError("Invalid screen")
    previous = revisions(current) if current else []
    old = {r["symbol"]: r for r in current["stocks"]} if current else {}
    if old and len(fresh) < len(old):
        raise ValueError("Partial screen")
    keep = set()
    if old:
        # Ineligible names lose priority. Never fill a new slot with stale evidence.
        retained = [s for s in fresh if s in old]
        protected = {s for s in retained if old[s].get("protect_until")
                     and datetime.fromisoformat(old[s]["protect_until"]) >= at.replace(second=0, microsecond=0)}
        keep.update(protected)
        for symbol in retained:
            if len(keep) >= len(old)-MAX_CHANGES:
                break
            keep.add(symbol)
        if len(keep) < len(old)-MAX_CHANGES:
            raise ValueError("Insufficient incumbent coverage")
    for symbol in fresh:
        if len(keep) >= LIMIT:
            break
        keep.add(symbol)
    stocks = []
    elapsed = (at-opening) // MINUTE
    confirmation = ((elapsed+WINDOW+INTERVAL-1)//INTERVAL)*INTERVAL
    for symbol, row in fresh.items():
        if symbol not in keep:
            continue
        prior = old.get(symbol, {})
        protect = opening + confirmation*MINUTE if old or len(stocks) < LIMIT//2 else opening
        stocks.append(dict(row, entered_at=prior.get("entered_at", at.isoformat()),
                           protect_until=prior.get("protect_until", protect.isoformat())))
    return dict(result, activated_at=at.isoformat(), stocks=stocks, previous=previous)


class DailyWatchlist:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.pending = self.pending_key = None
        self.key = None
        self.current = None
        self.retry_at = None
        self.error = ""

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)

    def update(self, at, opening):
        regular = at >= opening
        day = str(opening.date())
        stage = "confirmed" if regular else "preliminary"
        key = day, stage
        if key != self.key:
            self.key = key
            self.current = self.retry_at = None
            self.error = ""
            try:
                saved = load(self.root, day, stage)
                if saved:
                    stamp = datetime.fromisoformat(saved["as_of"])
                    active = datetime.fromisoformat(saved.get("activated_at", saved["as_of"]))
                    if (stamp.date() != opening.date() or (stamp >= opening) != regular
                            or not stamp <= active <= at or not saved["stocks"]):
                        raise ValueError("Invalid archive")
                    self.current = saved
            except (OSError, ValueError, KeyError, TypeError):
                self.error = "Watchlist archive unavailable"
        if self.pending and self.pending.done():
            future, self.pending = self.pending, None
            try:
                result = future.result()
                stamp = datetime.fromisoformat(result["as_of"])
                if ((result["day"], result["stage"]) != key or stamp.date() != opening.date()
                        or (stamp >= opening) != regular or not timedelta() <= at-stamp <= 2*MINUTE
                        or (self.current and stamp <= datetime.fromisoformat(self.current["as_of"]))):
                    raise ValueError("Expired screen")
                if regular:
                    result = activate(result, self.current, at, opening)
                save(self.root, result)
                self.current = result
                self.error = ""
                self.retry_at = None
            except Exception as exc:
                self.error = f"Watchlist {stage} failed ({type(exc).__name__})"
                self.retry_at = at + MINUTE if self.pending_key == key else None
        due = not self.current
        if self.current:
            stamp = datetime.fromisoformat(self.current["as_of"])
            due = at-stamp >= REFRESH if regular else stamp < opening-10*MINUTE <= at
        if due and not self.pending and (not self.retry_at or at >= self.retry_at):
            names = tuple(r["symbol"] for r in self.current["stocks"]) if self.current else ()
            self.pending_key = key
            self.pending = self.pool.submit(discover, opening, self.config, regular, names)
        if not self.current:
            return ()
        return tuple(row["symbol"] for row in self.current["stocks"])
