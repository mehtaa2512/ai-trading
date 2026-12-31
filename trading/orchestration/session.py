"""Advance trading sessions and commit each minute of decisions."""
import json
from datetime import datetime

from trading.orchestration.pipeline import scan
from trading.portfolio.book import equity


def tick(db, now, raw=None, paused=False, *, mode="rules", review=None, shortlist=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        config, book = map(json.loads, db.execute("SELECT config,book FROM trial").fetchone())
        for day, start, end, count, expected, valid in db.execute(
                "SELECT day,opening,closing,scans,expected,valid_quotes FROM days "
                "WHERE status IN ('scheduled','running') ORDER BY day").fetchall():
            start, end = map(datetime.fromisoformat, (start, end))
            if now < start:
                return "waiting"
            if now >= end:
                status = "missed" if not count else "incomplete" if (
                    count < expected or book["holdings"] or not valid) else "finished"
                db.execute("UPDATE days SET status=? WHERE day=?", (status, day))
                continue
            if raw is None:
                return "poll"
            if book.get("day") != day:
                book.update(day=day, start=equity(book), history={}, halted=False,
                            realized=0, entries=0)
            events = scan(book, raw, now, start, end, config, paused, mode=mode,
                          review=review, shortlist=shortlist)
            if events:
                db.executemany("INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",
                               [(now.isoformat(), *event, json.dumps(raw.get(event[0])))
                                for event in events])
                actions = [e[1] for e in events]
                value = equity(book)
                db.execute("UPDATE trial SET book=?", (json.dumps(book),))
                db.execute("""UPDATE days SET status='running',scans=scans+1,
                    valid_quotes=valid_quotes+?,buys=buys+?,sells=sells+?,
                    realized_cents=?,pnl_cents=?,equity_cents=?,open_positions=? WHERE day=?""",
                    (len(events)-actions.count("SKIP"), actions.count("BUY"), actions.count("SELL"),
                     book["realized"], value-book["start"], value, len(book["holdings"]), day))
            return "running"
        return "done"


def process_quotes(coordinator, at, raw, paused=False):
    coordinator.collect(at)
    for mode, conn in coordinator.db.items():
        shortlist = {}
        tick(conn, at, raw, paused, mode=mode,
             review=coordinator.active_review(mode, at), shortlist=shortlist)
        coordinator.schedule(mode, at, shortlist)
