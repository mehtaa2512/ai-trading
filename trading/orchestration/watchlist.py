"""One shared watchlist per New York session, independent of the model threads."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from trading.agents.universe import discover
from trading.storage.watchlists import load, save


class DailyWatchlist:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.pending = None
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
            self.current = load(self.root, day, stage)
            self.retry_at = None
            self.error = ""
        # Refresh the indicative screen once shortly before the opening auction.
        if self.current and not regular and opening - at <= timedelta(minutes=10):
            if opening - datetime.fromisoformat(self.current["as_of"]) > timedelta(minutes=10):
                self.current = None
        if self.pending and self.pending.done():
            future, self.pending = self.pending, None
            try:
                result = future.result()
                if (result["day"], result["stage"]) == key:
                    save(self.root, result)
                    self.current = result
                    self.error = ""
            except Exception as exc:
                self.error = f"Watchlist {stage} failed ({type(exc).__name__})"
                self.retry_at = at + timedelta(minutes=1)
        if not self.current and not self.pending and (not self.retry_at or at >= self.retry_at):
            self.pending = self.pool.submit(discover, opening, self.config, regular)
        if not self.current:
            return ()
        return tuple(row["symbol"] for row in self.current["stocks"])
