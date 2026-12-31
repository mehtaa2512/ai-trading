"""Export daily performance summaries to CSV."""
import csv
import os

from trading.config.settings import ROOT


def report(db, root=ROOT):
    rows = db.execute("SELECT * FROM days ORDER BY day")
    path = root / "daily.csv"
    temp = path.with_suffix(f".{os.getpid()}.tmp")
    with temp.open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([col[0] for col in rows.description])
        writer.writerows(rows)
    temp.replace(path)
