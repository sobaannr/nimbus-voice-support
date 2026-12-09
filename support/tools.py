"""Bound read-only capabilities shared by orchestration and MCP. No action tools."""
import json
import re
import time
from datetime import datetime, timezone
from . import db
from .config import ROOT

def search_knowledge(query: str, limit: int = 5):
    words = set(re.findall(r"[a-z]+", query.lower()))
    docs = json.loads((ROOT / "knowledge/policies.json").read_text())
    active = [dict(d, source=f"{d['id']}@v{d['version']}") for d in docs if d["active"]]
    active.sort(key=lambda d: len(words & set(re.findall(r"[a-z]+", d["title"].lower()+" "+d["text"].lower()))), reverse=True)
    return active[:max(1, min(limit, 5))]

class ScopedTools:
    def __init__(self, ticket_id: str, run_id: str | None = None, fault: str | None = None):
        self.ticket = db.ticket(ticket_id)
        self.run_id, self.fault = run_id, fault

    def call(self, name, fn):
        start = time.perf_counter()
        try:
            if self.fault == name: raise TimeoutError("Injected tool timeout")
            result = fn()
            db.event(self.ticket["id"], self.run_id, "tool", {"name":name,"ok":True,"latency_ms":(time.perf_counter()-start)*1000})
            return result
        except Exception as e:
            db.event(self.ticket["id"], self.run_id, "tool", {"name":name,"ok":False,"error":type(e).__name__,"latency_ms":(time.perf_counter()-start)*1000})
            raise

    def customer(self):
        def read():
            with db.connect() as c:
                row = c.execute("SELECT id,name,plan FROM customers WHERE id=?", (self.ticket["payload"]["customer_id"],)).fetchone()
            if not row: raise LookupError("Customer unavailable")
            return dict(row)
        return self.call("customer", read)

    def order(self):
        def read():
            p = self.ticket["payload"]
            with db.connect() as c:
                row = c.execute("SELECT * FROM orders WHERE id=? AND customer_id=?", (p["order_id"],p["customer_id"])).fetchone()
            return dict(row) if row else None
        return self.call("order", read)

    def knowledge(self):
        return self.call("knowledge", lambda: search_knowledge(self.ticket["payload"]["message"]))

    def record(self):
        return {k:self.ticket[k] for k in ("id","state","revision","payload")}

def refund_status(order, con):
    """Why an order is or is not refundable, decided by code so the model never has to guess."""
    if not order: return "order_not_found"
    if order["status"] != "settled": return "pending_authorization"
    if not order["duplicate_of"]: return "original_charge"
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(order["paid_at"])).total_seconds()/86400
    if not 0 <= age <= 30: return "outside_30_day_window"
    original = con.execute("SELECT * FROM orders WHERE id=?", (order["duplicate_of"],)).fetchone()
    if not (original and original["status"] == "settled" and
            all(original[k] == order[k] for k in ("customer_id","invoice","amount_cents","currency"))):
        return "not_a_matching_duplicate"
    if con.execute("SELECT 1 FROM refunds WHERE order_id=?", (order["id"],)).fetchone(): return "already_refunded"
    return "eligible"

def eligible(order, con):
    return refund_status(order, con) == "eligible"
