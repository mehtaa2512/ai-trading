"""Manage the SQLite schema, starting balances and assessment log."""
import json
import sqlite3

from trading.config.settings import ROOT
from trading.portfolio.book import portfolio


def connect(root=ROOT):
    root.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(root / "journal.sqlite", timeout=10)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS trial(id INTEGER PRIMARY KEY, config TEXT, book TEXT);
    CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY, opening TEXT, closing TEXT,
      status TEXT DEFAULT 'scheduled', scans INTEGER DEFAULT 0, expected INTEGER,
      valid_quotes INTEGER DEFAULT 0, buys INTEGER DEFAULT 0, sells INTEGER DEFAULT 0,
      realized_cents INTEGER, pnl_cents INTEGER, equity_cents INTEGER, open_positions INTEGER);
    CREATE TABLE IF NOT EXISTS decisions(at TEXT, symbol TEXT, action TEXT, reason TEXT,
      strategy TEXT, shares INTEGER, fill_cents INTEGER, pnl_cents INTEGER, quote TEXT);
    CREATE TABLE IF NOT EXISTS assessments(at TEXT, agent TEXT, model TEXT,
      evidence TEXT, result TEXT, error TEXT);
    CREATE TABLE IF NOT EXISTS entry_reviews(at TEXT, symbol TEXT, review_at TEXT,
      PRIMARY KEY(at, symbol));
    CREATE TABLE IF NOT EXISTS shadow(at TEXT, symbol TEXT, metrics TEXT, PRIMARY KEY(at,symbol));
    CREATE INDEX IF NOT EXISTS purchases ON decisions(at,symbol) WHERE action='BUY';
    CREATE TABLE IF NOT EXISTS errors(at TEXT, message TEXT);
    """)
    if "requested_quotes" not in {r[1] for r in db.execute("PRAGMA table_info(days)")}:
        with db:
            db.execute("ALTER TABLE days ADD COLUMN requested_quotes INTEGER DEFAULT 0")
            db.execute("UPDATE days SET requested_quotes=scans*50 WHERE scans>0")
    return db


def initialize(db, sessions, config):
    with db:
        db.execute("INSERT INTO trial VALUES(1,?,?)",
                   (json.dumps(config), json.dumps(portfolio(config))))
        for start, end in sessions:
            db.execute("INSERT INTO days(day,opening,closing,expected) VALUES(?,?,?,?)",
                       (str(start.date()), start.isoformat(), end.isoformat(),
                        int((end-start).total_seconds() // 60)))


def log(db, at, agent, model, evidence, result, error=""):
    with db:
        db.execute("INSERT INTO assessments VALUES(?,?,?,?,?,?)",
                   (at.isoformat(), agent, model, json.dumps(evidence), json.dumps(result), error))
