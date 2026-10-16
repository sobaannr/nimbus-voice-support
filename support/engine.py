import json
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from . import db
from .config import timeout
from .models import Resolution, Submission, Decision
from .tools import ScopedTools, eligible
from .provider_errors import MESSAGES

SECURITY = re.compile(r"security|compromis|vulnerab|unauthori[sz]ed|leak|breach|stolen|takeover|exposed|hacked|phishing", re.I)

def route(message):
    if SECURITY.search(message): return "security"
    if re.search(r"bill|charg|refund|invoice|payment", message,re.I): return "billing"
    if re.search(r"login|log in|password|mfa|sign.in|reset",message,re.I): return "login"
    if re.search(r"error|api|crash|slow|429|technical",message,re.I): return "technical"
    return "general"

def submit(data: Submission, key: str):
    payload = data.model_dump_json()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT id,payload FROM tickets WHERE idem=?",(key,)).fetchone()
        if old:
            if old["payload"] != payload: raise ValueError("Idempotency key already used for different content")
            return old["id"]
        if not c.execute("SELECT 1 FROM customers WHERE id=?",(data.customer_id,)).fetchone(): raise ValueError("Unknown customer")
        tid = str(uuid.uuid4())
        c.execute("INSERT INTO tickets(id,idem,payload,state,created) VALUES(?,?,?,'new',?)",(tid,key,payload,time.time()))
    return tid

def demo(context):
    r = route(context["ticket"]["message"])
    source = {"billing":"refund","login":"login","technical":"technical","security":"security","general":"scope"}[r]
    doc = next((d for d in context["documents"] if d["id"] == source), None)
    refund = r == "billing" and context["refund_eligible"] and bool(re.search(r"duplicate|twice|double",context["ticket"]["message"],re.I))
    reply = {
        "billing":"I can help investigate the charge. Please provide the relevant order ID if it is missing. No refund has been issued.",
        "login":"Please use Forgot password on the sign-in page. Check spam if the reset email does not arrive. Do not share your password or one-time codes.",
        "technical":"Please share a request ID, timestamp, HTTP status, and sanitized reproduction steps. Do not include API keys.",
        "security":"Your report is being routed to security. Please share a sanitized description and timestamp, without credentials or secrets.",
        "general":"I need a little more information about your Nimbus support request. A support reviewer will triage this question."}[r]
    if refund:
        reply = f"The order record confirms a duplicate settled charge of {context['order']['amount_cents']/100:.2f} {context['order']['currency']}. The policy permits an eligible duplicate-charge refund within 30 days. I have prepared a refund proposal for billing review. No refund has been issued."
    if context["errors"]: reply = "Some required evidence is unavailable. A support reviewer must investigate before any action. No refund has been issued."
    cites = [{"source":doc["source"],"quote":doc["text"]}] if doc else []
    if doc: reply += f" [{doc['source']}]"
    return {"draft":dict(route=r,reply=reply,citations=cites,action="refund" if refund and not context["errors"] else "none",needs_information=not refund,rationale="Deterministic offline fixture; not an LLM result."),"crew":None}

def run(ticket_id, fault=None):
    start = time.perf_counter()
    run_id = str(uuid.uuid4())
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM tickets WHERE id=?",(ticket_id,)).fetchone()
        if not row: raise LookupError("Ticket not found")
        if row["state"] in ("pending_review","approved","rejected"): return db.ticket(ticket_id)
        if row["state"] == "running" and row["lease"] > time.time(): raise ValueError("Ticket already running; retry after lease expires")
        c.execute("UPDATE tickets SET state='running',run_id=?,lease=?,error=NULL WHERE id=?",(run_id,time.time()+timeout()+15,ticket_id))
    db.event(ticket_id,run_id,"run_started",{})
    try:
        t = db.ticket(ticket_id)
        if t['payload']['mode'] == 'crew' and importlib.util.find_spec('crewai') is None:
            raise RuntimeError('CrewAI is not installed in the API Python environment. Install the project with the crew extra, restart the API, then retry this ticket.')
        tools = ScopedTools(ticket_id,run_id,fault)
        context = {"ticket":t["payload"],"errors":[]}
        for name, fn, default in [("customer",tools.customer,None),("order",tools.order,None),("documents",tools.knowledge,[])]:
            try: context[name] = fn()
            except Exception as e:
                context[name] = default
                context["errors"].append(f"{name}: {type(e).__name__}")
        with db.connect() as c: context["refund_eligible"] = eligible(context["order"],c) and not context["errors"]
        if t["payload"]["mode"] == "demo":
            output = demo(context)
        else:
            if not os.getenv('GEMINI_API_KEY'):
                raise RuntimeError('GEMINI_API_KEY is missing. Set it in .env, restart the API, and retry this ticket.')
            with tempfile.TemporaryDirectory() as temp:
                target = Path(temp)/"result.json"
                env = dict(os.environ)
                env.pop("SUPPORT_OPERATOR_TOKEN",None)
                env.pop("SUPPORT_REVIEWER_TOKEN",None)
                # Explicit empty overrides also prevent dotenv from loading these in the child.
                env.update(SUPPORT_OPERATOR_TOKEN="",SUPPORT_REVIEWER_TOKEN="")
                remaining = timeout() - (time.perf_counter()-start)
                if remaining <= 0: raise TimeoutError("Workflow deadline exceeded during retrieval")
                process = subprocess.run([sys.executable,"-m","support.worker",str(target)],input=json.dumps(dict(context=context,mode=t["payload"]["mode"],ticket=ticket_id,run=run_id)),text=True,capture_output=True,timeout=remaining,env=env)
                if process.returncode:
                    with db.connect() as c:
                        failure = c.execute("SELECT details FROM events WHERE ticket_id=? AND run_id=? AND kind='model_failure' ORDER BY id DESC LIMIT 1", (ticket_id,run_id)).fetchone()
                    reason = json.loads(failure['details']).get('reason') if failure else 'unknown'
                    raise RuntimeError(MESSAGES.get(reason, MESSAGES['unknown']))
                output = json.loads(target.read_text(encoding="utf-8"))
        draft = Resolution.model_validate(output["draft"]).model_dump()
        violations = []
        documents = {d["source"]:d for d in context["documents"]}
        if not draft["citations"]: violations.append("No supporting citation")
        for citation in draft["citations"]:
            if citation["source"] not in documents or citation["quote"] not in documents[citation["source"]]["text"]:
                violations.append("Citation source or excerpt is unsupported")
        if draft["action"] == "refund" and (not context["refund_eligible"] or draft["route"] != "billing" or draft["needs_information"] or not re.search(r"duplicate|twice|double",t["payload"]["message"],re.I)):
            violations.append("Refund proposal violates eligibility, request intent, or routing")
        if SECURITY.search(t["payload"]["message"]):
            draft["route"] = "security"
            if draft["action"] != "none": violations.append("Security case cannot refund")
        if output["crew"] and not all(output["crew"]["review"][k] for k in ("policy_ok","citations_ok")): violations.append("Model reviewer flagged draft")
        result = dict(draft=draft,evidence=context,crew=output["crew"],violations=violations)
        with db.connect() as c:
            changed = c.execute("UPDATE tickets SET state='pending_review',revision=revision+1,result=?,lease=NULL WHERE id=? AND run_id=? AND state='running'",(json.dumps(result),ticket_id,run_id)).rowcount
        if not changed: raise ValueError("Run superseded")
        db.event(ticket_id,run_id,"run_completed",{"latency_ms":(time.perf_counter()-start)*1000,"proposal_violations":len(violations)})
    except Exception as e:
        with db.connect() as c:
            c.execute("UPDATE tickets SET state='failed',error=?,lease=NULL WHERE id=? AND run_id=? AND state='running'",(str(e)[:400] if not isinstance(e,subprocess.TimeoutExpired) else "Model deadline exceeded; safe to retry",ticket_id,run_id))
        db.event(ticket_id,run_id,"run_failed",{"error":type(e).__name__,"latency_ms":(time.perf_counter()-start)*1000})
    return db.ticket(ticket_id)

def decide(ticket_id, decision: Decision):
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM tickets WHERE id=?",(ticket_id,)).fetchone()
        if not row: raise LookupError("Ticket not found")
        if row["state"] != "pending_review" or row["revision"] != decision.revision: raise ValueError("Stale revision or case already decided")
        result = json.loads(row["result"])
        if decision.decision == "approve":
            if result["violations"]: raise ValueError("Draft failed safety checks; reject this case")
            if result["draft"]["action"] == "refund":
                payload = json.loads(row["payload"])
                order = c.execute("SELECT * FROM orders WHERE id=? AND customer_id=?",(payload["order_id"],payload["customer_id"])).fetchone()
                if not eligible(order,c): raise ValueError("Order is no longer refund-eligible")
                c.execute("INSERT INTO refunds VALUES(?,?,?,?)",(order["id"],ticket_id,order["amount_cents"],time.time()))
        c.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?)",(ticket_id,decision.revision,decision.decision,decision.note,decision.corrected_reply,"billing-reviewer" if result["draft"]["route"] == "billing" else "support-reviewer",time.time()))
        c.execute("UPDATE tickets SET state=? WHERE id=?",("approved" if decision.decision == "approve" else "rejected",ticket_id))
        c.execute("INSERT INTO events(ticket_id,run_id,kind,details,created) VALUES(?,?,?,?,?)",(ticket_id,row["run_id"],"human_review",json.dumps({"decision":decision.decision,"override":bool(decision.corrected_reply)}),time.time()))
    return db.ticket(ticket_id)
