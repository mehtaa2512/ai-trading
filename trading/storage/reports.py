"""Export daily performance summaries to CSV."""
import csv
import os

from trading.config.settings import ROOT
from trading.portfolio.objective import daily_result
from trading.storage.strategy_comparison import from_journal
from trading.storage.watchlists import load, rotation
from trading.storage.postmortem import signal_outcomes, summary
from trading.storage.rejections import rejected_signals
from trading.storage.daily import csv_text, daily_details, strategy_results


def report(db, root=ROOT, *, compare_python=True):
    rows = db.execute("SELECT * FROM days ORDER BY day")
    path = root / "daily.csv"
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    with temp.open("w", newline="") as file:
        writer = csv.writer(file)
        columns = [col[0] for col in rows.description]
        fields = ["target_pct", "target_cents", "return_pct", "target_status"]
        writer.writerow(columns + fields)
        for row in rows:
            score = daily_result(dict(zip(columns, row)))
            writer.writerow([*row, *(score[k] for k in fields)])
    temp.replace(path)

    # Completed sessions are immutable. Rebuild any missing files from the journal.
    details = None
    for day, activity in db.execute("""
            SELECT day,buys+sells+open_positions FROM days
            WHERE status IN ('finished','incomplete') AND scans>0"""):
        folder = root / day
        if compare_python and not (folder / "python_comparison.csv").exists():
            try:
                screen = load(root, day, "confirmed")
                if screen:
                    export(folder / "watchlist_rotation.csv", list(rotation(screen)))
                    results, fills = from_journal(db, screen)
                    export(folder / "python_fills.csv", fills)
                    export(folder / "python_comparison.csv", results)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                print("Python comparison unavailable", day, type(exc).__name__, flush=True)
        if activity:
            for i, kind in enumerate(("stocks", "trades", "strategies")):
                path = folder / f"{kind}.csv"
                if not path.exists():
                    if details is None:
                        details = daily_details(db)
                    rows = strategy_results(details[day][1]) if kind == "strategies" else details[day][i]
                    export(path, rows)
        paths = [folder / f"{kind}.csv" for kind in ("postmortem", "postmortem_summary", "rejections")]
        if not all(path.exists() for path in paths):
            outcomes = signal_outcomes(db, day)
            for path, rows in zip(paths, (outcomes, summary(outcomes),
                                          rejected_signals(db, day, outcomes=outcomes))):
                if not path.exists():
                    export(path, rows)


def export(path, rows):
    path.parent.mkdir(exist_ok=True)
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(csv_text(rows) if rows else "", encoding="utf-8")
    temp.replace(path)
