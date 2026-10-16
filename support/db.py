import json
import sqlite3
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

def init():
    with connect() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS customers(id TEXT PRIMARY KEY, name TEXT, plan TEXT);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customers(id), invoice TEXT, amount_cents INTEGER, currency TEXT, paid_at TEXT, duplicate_of TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, idem TEXT UNIQUE, payload TEXT, state TEXT, revision INTEGER DEFAULT 0, run_id TEXT, lease REAL, result TEXT, error TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS refunds(order_id TEXT PRIMARY KEY, ticket_id TEXT, amount_cents INTEGER, created REAL);
        CREATE TABLE IF NOT EXISTS decisions(ticket_id TEXT PRIMARY KEY, revision INTEGER, decision TEXT, note TEXT, corrected_reply TEXT, reviewer TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT, run_id TEXT, kind TEXT, details TEXT, created REAL);
        ''')
        c.executemany("INSERT OR IGNORE INTO customers VALUES(?,?,?)", [("cus_ada","Ada Chen","Pro"),("cus_ben","Ben Ortiz","Starter")])
        recent = (datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
        old = (datetime.now(timezone.utc)-timedelta(days=60)).isoformat()
        c.executemany("INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?,?,?,?)", [
            ("ord_original","cus_ada","inv_100",2900,"USD",recent,None,"settled"),
            ("ord_duplicate","cus_ada","inv_100",2900,"USD",recent,"ord_original","settled"),
            ("ord_pending","cus_ada","inv_100",2900,"USD",recent,"ord_original","pending"),
            ("ord_old","cus_ada","inv_100",2900,"USD",old,"ord_original","settled"),
            ("ord_ben","cus_ben","inv_200",1900,"USD",recent,None,"settled")])

def event(ticket, run, kind, details):
    import time
    with connect() as c:
        c.execute("INSERT INTO events(ticket_id,run_id,kind,details,created) VALUES(?,?,?,?,?)", (ticket,run,kind,json.dumps(details),time.time()))

def ticket(ticket_id):
    with connect() as c:
        row = c.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if row is None:
        raise LookupError("Ticket not found")
    d = dict(row)
    for key in ("payload", "result"):
        if d[key]: d[key] = json.loads(d[key])
    return d
