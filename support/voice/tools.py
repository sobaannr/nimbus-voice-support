import asyncio
import time
from support import db
from support.tools import search_knowledge, eligible
from . import store


class VoiceTools:
    """The bound scope is supplied by the server, never by model arguments."""
    def __init__(self, session_id, generation, deadline=3.0):
        self.sid, self.generation, self.deadline = session_id, generation, deadline
        self.failures = {}

    def scope(self):
        s = store.get(self.sid)
        if s["generation"] != self.generation or s["state"] in ("closed","human") or s["expires"] <= time.time():
            raise ValueError("This voice connection is no longer active")
        return s

    async def _read(self, name, read):
        start = time.perf_counter()
        failure = self.failures.get(name, (0,0))
        if failure[0] >= 2 and time.monotonic()-failure[1] < 30:
            return {"ok":False,"error":"temporarily_unavailable","next_step":"Offer human support; do not infer missing evidence."}
        try:
            self.scope()
            result = await asyncio.wait_for(asyncio.to_thread(read), timeout=self.deadline)
            self.scope()  # discard stale results after an interruption/reconnect/human takeover
            self.failures.pop(name,None)
            store.event(self.sid,"voice_tool",{"name":name,"ok":True,"latency_ms":(time.perf_counter()-start)*1000})
            return {"ok":True,**result}
        except (TimeoutError, LookupError, ValueError, OSError) as exc:
            self.failures[name] = (failure[0]+1,time.monotonic())
            store.event(self.sid,"voice_tool",{"name":name,"ok":False,"error":type(exc).__name__,"latency_ms":(time.perf_counter()-start)*1000})
            return {"ok":False,"error":"evidence_unavailable","next_step":"Do not guess. Offer escalation and wait for caller confirmation."}
        except Exception as exc:
            # Provider/database exceptions must never expose keys or connection strings to the model.
            self.failures[name] = (failure[0]+1,time.monotonic())
            store.event(self.sid,"voice_tool",{"name":name,"ok":False,"error":type(exc).__name__})
            return {"ok":False,"error":"evidence_unavailable","next_step":"Offer human support."}

    async def customer(self):
        def read():
            s = self.scope()
            if not s["customer_id"]: return {"verified":False,"customer":None,"instruction":"Human identity verification required. Do not disclose account records."}
            with db.connect() as c:
                row = c.execute("SELECT id,name,plan FROM customers WHERE id=?",(s["customer_id"],)).fetchone()
            if not row: raise LookupError("Customer unavailable")
            return {"verified":True,"customer":dict(row)}
        return await self._read("customer",read)

    async def order(self):
        def read():
            s = self.scope()
            if not s["customer_id"] or not s["order_id"]:
                return {"order":None,"verified":False,"instruction":"No verified order is attached. Ask for human support; do not select an account from spoken IDs."}
            with db.connect() as c:
                row = c.execute("SELECT * FROM orders WHERE id=? AND customer_id=?",(s["order_id"],s["customer_id"])).fetchone()
                allowed = eligible(row,c)
            return {"order":dict(row) if row else None,"refund_eligible_for_review":allowed,
                    "instruction":"This is a read-only check. A human must authorize any refund. Never claim a refund was issued."}
        return await self._read("order",read)

    async def policies(self, query):
        def read():
            documents = search_knowledge(query[:2000],3)
            store.event(self.sid,"policy_evidence",{"sources":[d["source"] for d in documents],"documents":documents})
            return {"documents":documents,"instruction":"Only describe facts supported by these excerpts. Cite the policy title and version. Offer human review for uncertainty."}
        return await self._read("policies",read)

    async def offer_human(self, reason):
        self.scope()
        result = store.offer(self.sid,reason)
        return {"ok":True,**result,"instruction":"Ask the caller the confirmation question. No case is created until a subsequent explicit caller confirmation. Never confirm on their behalf."}
