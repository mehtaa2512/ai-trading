"""Observe committed purchases asynchronously, without changing portfolio state."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from trading.agents.shadow import evaluate


class ShadowMonitor:
    def __init__(self, databases):
        self.db = databases
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.pending = {}

    def update(self):
        for cutoff, (future, entries) in list(self.pending.items()):
            if not future.done():
                continue
            try:
                results = future.result()
            except Exception:
                results = {}
            for db, at, symbol in entries:
                with db:
                    db.execute("INSERT OR IGNORE INTO shadow VALUES(?,?,?)",
                               (at, symbol, json.dumps(results.get(symbol, {}), allow_nan=False)))
            del self.pending[cutoff]

        batches = {}
        for db in self.db.values():
            for at, symbol, opening in db.execute("""
                SELECT d.at,d.symbol,t.opening FROM decisions d
                JOIN days t ON t.day=substr(d.at,1,10)
                LEFT JOIN shadow s ON s.at=d.at AND s.symbol=d.symbol
                WHERE d.action='BUY' AND s.at IS NULL"""):
                cutoff = datetime.fromisoformat(at).replace(second=0, microsecond=0)
                if cutoff not in self.pending:
                    batches.setdefault((opening, cutoff), []).append((db, at, symbol))
        for (opening, cutoff), entries in batches.items():
            symbols = sorted({s for _, _, s in entries})
            job = self.pool.submit(evaluate, datetime.fromisoformat(opening), cutoff, symbols)
            self.pending[cutoff] = job, entries

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
