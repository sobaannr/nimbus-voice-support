import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from .config import db_path

@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

BASE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY, name TEXT, plan TEXT);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customers(id), invoice TEXT, amount_cents INTEGER, currency TEXT, paid_at TEXT, duplicate_of TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, idem TEXT UNIQUE, payload TEXT, state TEXT, revision INTEGER DEFAULT 0, run_id TEXT, lease REAL, result TEXT, error TEXT, created REAL);
CREATE TABLE IF NOT EXISTS refunds(order_id TEXT PRIMARY KEY, ticket_id TEXT, amount_cents INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS decisions(ticket_id TEXT PRIMARY KEY, revision INTEGER, decision TEXT, note TEXT, corrected_reply TEXT, reviewer TEXT, created REAL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT, run_id TEXT, kind TEXT, details TEXT, created REAL);
'''

# Append-only list. Each entry runs once, in order, tracked by PRAGMA user_version.
# Never edit or reorder an applied migration; add a new one instead.
MIGRATIONS = [
    # 1: indexes for per-ticket audit reads, the case queue and metric aggregation.
    '''CREATE INDEX IF NOT EXISTS events_ticket ON events(ticket_id,id);
       CREATE INDEX IF NOT EXISTS events_kind ON events(kind);
       CREATE INDEX IF NOT EXISTS tickets_created ON tickets(created);''',
]

def migrate(c):
    current = c.execute("PRAGMA user_version").fetchone()[0]
    for version, script in enumerate(MIGRATIONS[current:], start=current + 1):
        c.executescript(script)
        c.execute(f"PRAGMA user_version={version}")

# Synthetic fixtures. Charge dates are relative to now so the demo stays evergreen:
# ord_duplicate is always 2 days old (eligible) and ord_old always 60 days (expired).
FIXTURE_ORDERS = [
    ("ord_original", "cus_ada", "inv_100", 2900, "USD", 2, None, "settled"),
    ("ord_duplicate", "cus_ada", "inv_100", 2900, "USD", 2, "ord_original", "settled"),
    ("ord_pending", "cus_ada", "inv_100", 2900, "USD", 2, "ord_original", "pending"),
    ("ord_old", "cus_ada", "inv_100", 2900, "USD", 60, "ord_original", "settled"),
    ("ord_ben", "cus_ben", "inv_200", 1900, "USD", 2, None, "settled"),
]

def refresh_fixtures():
    return os.getenv("SUPPORT_REFRESH_FIXTURE_DATES", "true").lower() != "false"

def init():
    with connect() as c:
        c.executescript("PRAGMA journal_mode=WAL;" + BASE_SCHEMA)
        migrate(c)
        c.executemany("INSERT OR IGNORE INTO customers VALUES(?,?,?)", [("cus_ada","Ada Chen","Pro"),("cus_ben","Ben Ortiz","Starter")])
        now = datetime.now(timezone.utc)
        rows = [(i, cus, inv, amt, cur, (now-timedelta(days=age)).isoformat(), dup, status)
                for i, cus, inv, amt, cur, age, dup, status in FIXTURE_ORDERS]
        c.executemany("INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?,?,?,?)", rows)
        if refresh_fixtures():
            # Only the charge date moves. Status changes and recorded refunds are kept,
            # so an already refunded duplicate stays ineligible.
            c.executemany("UPDATE orders SET paid_at=? WHERE id=?", [(r[5], r[0]) for r in rows])

def event(ticket, run, kind, details):
    with connect() as c:
        c.execute("INSERT INTO events(ticket_id,run_id,kind,details,created) VALUES(?,?,?,?,?)", (ticket,run,kind,json.dumps(details),time.time()))

def _ticket_row(row):
    d = dict(row)
    for key in ("payload", "result"):
        if d[key]: d[key] = json.loads(d[key])
    return d

def ticket(ticket_id):
    with connect() as c:
        row = c.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if row is None:
        raise LookupError("Ticket not found")
    return _ticket_row(row)

def recent_tickets(limit=100):
    with connect() as c:
        rows = c.execute("SELECT * FROM tickets ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
    return [_ticket_row(r) for r in rows]
