"""SQLite voice state. No provider SDKs and no model-authorized writes to money."""
import hashlib
import json
import secrets
import time
import uuid
from support import db, engine
from support.engine import UNVERIFIED_PLAN
from support.models import Submission

SESSION_SECONDS = 3600
OFFER_SECONDS = 120


def init():
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS voice_sessions(
          id TEXT PRIMARY KEY, request_key TEXT UNIQUE, request_payload TEXT,
          customer_id TEXT, order_id TEXT, channel TEXT NOT NULL,
          room TEXT UNIQUE NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
          capability_hash TEXT, expires REAL NOT NULL, state TEXT NOT NULL,
          offer TEXT, ticket_id TEXT, worker_id TEXT, lease REAL,
          created REAL NOT NULL, updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS voice_turns(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES voice_sessions(id),
          item_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL,
          interrupted INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL,
          UNIQUE(session_id,item_id));
        CREATE TABLE IF NOT EXISTS voice_events(
          id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES voice_sessions(id),
          kind TEXT NOT NULL, details TEXT NOT NULL, created REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS voice_turns_session ON voice_turns(session_id,seq);
        CREATE INDEX IF NOT EXISTS voice_events_session ON voice_events(session_id,id);
        ''')


def _event(c, sid, kind, details):
    c.execute("INSERT INTO voice_events(session_id,kind,details,created) VALUES(?,?,?,?)",
              (sid, kind, json.dumps(details), time.time()))


def event(sid, kind, details):
    with db.connect() as c:
        _event(c, sid, kind, details)


def get(sid):
    with db.connect() as c:
        row = c.execute("SELECT * FROM voice_sessions WHERE id=?", (sid,)).fetchone()
    if row is None:
        raise LookupError("Voice session not found")
    out = dict(row)
    out["offer"] = json.loads(out["offer"]) if out["offer"] else None
    return out


def by_room(room):
    with db.connect() as c:
        row = c.execute("SELECT id FROM voice_sessions WHERE room=?", (room,)).fetchone()
    return get(row["id"]) if row else None


def public(sid):
    state = get(sid)
    for key in ("capability_hash", "request_key", "request_payload", "worker_id", "lease"):
        state.pop(key, None)
    with db.connect() as c:
        state["turns"] = [dict(r) for r in c.execute(
            "SELECT * FROM voice_turns WHERE session_id=? ORDER BY seq DESC LIMIT 100", (sid,))][::-1]
        state["events"] = [dict(r, details=json.loads(r["details"])) for r in c.execute(
            "SELECT * FROM voice_events WHERE session_id=? ORDER BY id DESC LIMIT 100", (sid,))][::-1]
    return state


def create(data, key):
    payload = data.model_dump_json()
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        previous = c.execute("SELECT * FROM voice_sessions WHERE request_key=?", (key,)).fetchone()
        if previous:
            if previous["request_payload"] != payload:
                raise ValueError("Voice idempotency key already used for different input")
            if previous["expires"] < time.time() or previous["state"] == "closed":
                raise ValueError("Session ended; create a new call with a new request key")
            sid = previous["id"]
            c.execute("UPDATE voice_sessions SET capability_hash=? WHERE id=?", (_hash(token), sid))
        else:
            customer = c.execute("SELECT plan FROM customers WHERE id=?", (data.customer_id,)).fetchone()
            if not customer or customer["plan"] == UNVERIFIED_PLAN:
                raise ValueError("Unknown customer")
            if data.order_id and not c.execute("SELECT 1 FROM orders WHERE id=? AND customer_id=?", (data.order_id, data.customer_id)).fetchone():
                raise ValueError("Order unavailable for this customer")
            sid = str(uuid.uuid4())
            now = time.time()
            c.execute("""INSERT INTO voice_sessions(id,request_key,request_payload,customer_id,order_id,
                channel,room,capability_hash,expires,state,created,updated) VALUES(?,?,?,?,?,'browser',?,?,?,'ready',?,?)""",
                (sid,key,payload,data.customer_id,data.order_id,f"voice-{sid}-0",_hash(token),now+SESSION_SECONDS,now,now))
            _event(c,sid,"consent",{"audio_processing":True,"transcript_storage":True})
    return get(sid), token


def create_phone(room):
    """SIP caller ID is not proof of customer identity. No account access."""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT id FROM voice_sessions WHERE room=?", (room,)).fetchone()
        if old: return old["id"]
        sid, now = str(uuid.uuid4()), time.time()
        c.execute("""INSERT INTO voice_sessions(id,channel,room,expires,state,created,updated)
            VALUES(?,'phone',?,?,'ready',?,?)""", (sid,room,now+SESSION_SECONDS,now,now))
        _event(c,sid,"phone_connected",{"account_verified":False})
    return sid


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def authorized(sid, token):
    s = get(sid)
    return bool(s["capability_hash"] and s["expires"] > time.time() and
                secrets.compare_digest(s["capability_hash"], _hash(token)))


def state(sid, value, generation=None):
    with db.connect() as c:
        sql = "UPDATE voice_sessions SET state=?,updated=? WHERE id=? AND state NOT IN ('closed','human')"
        args = [value,time.time(),sid]
        if generation is not None:
            sql += " AND generation=?"
            args.append(generation)
        c.execute(sql,args)


def resume(sid):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM voice_sessions WHERE id=?",(sid,)).fetchone()
        if not row: raise LookupError("Voice session not found")
        if row["expires"] <= time.time() or row["state"] in ("closed","human"):
            raise ValueError("Session cannot be resumed")
        if row["lease"] and row["lease"] > time.time():
            raise ValueError("Agent is still connected; rejoin the existing room")
        gen = row["generation"]+1
        c.execute("UPDATE voice_sessions SET generation=?,room=?,state='ready',worker_id=NULL,lease=NULL,offer=NULL,updated=? WHERE id=?",
                  (gen,f"voice-{sid}-{gen}",time.time(),sid))
        _event(c,sid,"resumed",{"generation":gen})
    return get(sid)


def claim(sid, generation, worker):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        count = c.execute("""UPDATE voice_sessions SET worker_id=?,lease=?,state='active',updated=?
            WHERE id=? AND generation=? AND expires>? AND state NOT IN ('closed','human')
            AND (lease IS NULL OR lease<?)""", (worker,time.time()+30,time.time(),sid,generation,time.time(),time.time())).rowcount
    return count == 1


def heartbeat(sid, generation, worker):
    with db.connect() as c:
        count = c.execute("""UPDATE voice_sessions SET lease=? WHERE id=? AND generation=? AND worker_id=?
            AND state NOT IN ('closed','human') AND expires>?""",(time.time()+30,sid,generation,worker,time.time())).rowcount
    return count == 1


def release(sid, generation, worker):
    with db.connect() as c:
        c.execute("""UPDATE voice_sessions SET lease=NULL,worker_id=NULL,
            state=CASE WHEN state IN ('closed','human','awaiting_human') THEN state ELSE 'degraded' END
            WHERE id=? AND generation=? AND worker_id=?""",(sid,generation,worker))


def add_turn(sid, generation, item_id, role, text, interrupted=False, created_at=None):
    if role not in ("user","assistant") or not text.strip(): return False
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT generation,state FROM voice_sessions WHERE id=?",(sid,)).fetchone()
        if not row or row["generation"] != generation or row["state"] in ("closed","human"): return False
        changed = c.execute("INSERT OR IGNORE INTO voice_turns(session_id,item_id,role,text,interrupted,created) VALUES(?,?,?,?,?,?)",
                            (sid,item_id,role,text[:8000],int(interrupted),created_at or time.time())).rowcount
    return changed == 1


def history(sid, limit=20):
    with db.connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM voice_turns WHERE session_id=? ORDER BY seq DESC LIMIT ?",(sid,limit))][::-1]


def offer(sid, reason):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM voice_sessions WHERE id=?",(sid,)).fetchone()
        if not row or row["state"] in ("closed","human") or row["expires"] <= time.time():
            raise ValueError("Voice session has ended")
        if row["ticket_id"]: return {"ticket_id":row["ticket_id"],"already_created":True}
        old = json.loads(row["offer"]) if row["offer"] else None
        if old and old["expires"] > time.time(): return old
        seq = c.execute("SELECT coalesce(max(seq),0) FROM voice_turns WHERE session_id=? AND role='user'",(sid,)).fetchone()[0]
        value = {"id":str(uuid.uuid4()),"reason":reason[:1000],"expires":time.time()+OFFER_SECONDS,"after_user_seq":seq,"armed_at":None,
                 "question":"May I create a support case and connect you with a human? Say yes, please, or use Confirm escalation."}
        c.execute("UPDATE voice_sessions SET offer=? WHERE id=?",(json.dumps(value),sid))
        _event(c,sid,"escalation_offered",{"offer_id":value["id"]})
    return value


def clear_offer(sid):
    with db.connect() as c:
        c.execute("UPDATE voice_sessions SET offer=NULL WHERE id=?",(sid,))
        _event(c,sid,"escalation_declined",{})


def arm_offer(sid, text, interrupted):
    """Voice consent is enabled only after the complete confirmation question plays."""
    if interrupted or "may i create a support case" not in text.lower() or "human" not in text.lower(): return
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT offer FROM voice_sessions WHERE id=?",(sid,)).fetchone()
        pending = json.loads(row["offer"]) if row and row["offer"] else None
        if pending and pending["expires"] > time.time() and not pending.get("armed_at"):
            pending["armed_at"] = time.time()
            c.execute("UPDATE voice_sessions SET offer=? WHERE id=?",(json.dumps(pending),sid))


def confirm(sid, offer_id, source):
    """Called by authenticated browser confirmation or observed final caller speech, never an LLM tool."""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        s = c.execute("SELECT * FROM voice_sessions WHERE id=?",(sid,)).fetchone()
        if not s: raise LookupError("Voice session not found")
        if s["state"] in ("closed","human") or s["expires"] <= time.time(): raise ValueError("Session has ended")
        if s["ticket_id"]:
            tid = s["ticket_id"]
        else:
            pending = json.loads(s["offer"]) if s["offer"] else None
            if not pending or pending["id"] != offer_id or pending["expires"] <= time.time():
                raise ValueError("Escalation offer expired or changed; ask again")
            rows = c.execute("SELECT text FROM voice_turns WHERE session_id=? AND role='user' ORDER BY seq",(sid,)).fetchall()
            security = any(engine.SECURITY.search(r["text"]) for r in rows)
            prefix = "Security report from voice caller. " if security else "Voice support request: "
            message = prefix + "\n".join(r["text"] for r in rows[-12:])[-(8000-len(prefix)):]
            if len(message) < 30: message += " Caller requested human assistance."
            customer = s["customer_id"]
            if not customer:
                # One placeholder per call, so unrelated phone callers never share a case history.
                # Operators cannot open tickets or browser calls for Unverified records.
                customer = "cus_unverified" + sid.replace("-","")[:12]
                c.execute("INSERT OR IGNORE INTO customers VALUES(?,?,?)",(customer,"Unverified phone caller",UNVERIFIED_PLAN))
            payload = Submission(customer_id=customer,order_id=s["order_id"],message=message[-8000:],mode="demo")
            tid = str(uuid.uuid4())
            c.execute("INSERT INTO tickets(id,idem,payload,state,created) VALUES(?,?,?,'new',?)",
                      (tid,"voice-escalation-"+sid,payload.model_dump_json(),time.time()))
            c.execute("UPDATE voice_sessions SET ticket_id=?,state='awaiting_human',offer=NULL WHERE id=?",(tid,sid))
            _event(c,sid,"escalation_confirmed",{"ticket_id":tid,"source":source})
    # A restart after the transaction can safely finish this deterministic draft on retry.
    try:
        return engine.run(tid)
    except ValueError:
        # The case already exists; concurrent confirmations share its in-progress draft.
        existing = db.ticket(tid)
        if existing["state"] == "running": return existing
        raise


def observe_confirmation(sid, generation, item_id, text):
    """Only exact standalone consent is accepted, not model-supplied 'confirmed' flags."""
    import re
    s = get(sid)
    pending = s["offer"]
    if generation != s["generation"] or not pending or pending["expires"] <= time.time(): return None
    with db.connect() as c:
        turn = c.execute("SELECT seq,created FROM voice_turns WHERE session_id=? AND item_id=? AND role='user'",(sid,item_id)).fetchone()
    if not turn or turn["seq"] <= pending["after_user_seq"] or not pending.get("armed_at") or turn["created"] <= pending["armed_at"]: return None
    normalized = re.sub(r"[^a-z ]", "", text.lower()).strip()
    if normalized in {"no","no thanks","no thank you","cancel"}:
        clear_offer(sid)
        return {"declined":True}
    if normalized in {"yes","yes please","yes i confirm","please connect me","please escalate"}:
        return confirm(sid,pending["id"],"final_caller_transcript")
    return None
