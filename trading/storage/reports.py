"""Export daily performance summaries to CSV."""
import csv
import os

from trading.config.settings import ROOT
from trading.portfolio.objective import daily_result
from trading.storage.daily import csv_text, daily_details


def report(db, root=ROOT):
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
    for (day,) in db.execute("""SELECT day FROM days WHERE status IN ('finished','incomplete')
                            AND scans>0 AND (buys+sells+open_positions)>0"""):
        for i, kind in enumerate(("stocks", "trades")):
            path = root / day / f"{kind}.csv"
            if path.exists():
                continue
            if details is None:
                details = daily_details(db)
            rows = details[day][i]
            if rows:
                path.parent.mkdir(exist_ok=True)
                temp = path.with_suffix(f".{os.getpid()}.tmp")
                temp.write_text(csv_text(rows), encoding="utf-8")
                temp.replace(path)
