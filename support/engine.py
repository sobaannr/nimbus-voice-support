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
from .tools import ScopedTools, eligible, refund_status
from .provider_errors import MESSAGES

# "Unauthorized charge/payment" is the most common way customers describe a billing
# dispute, so it routes to billing. Unauthorized access, logins etc. remain security.
SECURITY = re.compile(
    r"security|compromis|vulnerab|leak|breach|stolen|takeover|exposed|hacked|phishing"
    r"|unauthori[sz]ed(?!\s+(?:card\s+)?(?:charges?|payments?|transactions?|debits?|billing)\b)",
    re.I)
REFUND_INTENT = re.compile(r"\bduplicate|\btwice\b|\bdouble[- ]?(?:charg|bill)", re.I)
UNVERIFIED_PLAN = "Unverified"
# Reply wording the customer would read as a refund decision. Live review found drafts saying
# "a refund proposal awaits billing review" when the application proposed none.
PROPOSAL_CLAIM = re.compile(
    r"\brefund proposal\b[^.]{0,40}\bawait|\b(?:prepared|submitted|created|filed|made|opened) (?:a |your )?refund proposal",
    re.I)
REFUND_DONE_CLAIM = re.compile(
    # Past tense only: the policy itself says "approve before a refund is recorded".
    r"(?<!\bno )\brefunds? (?:(?:has|have)(?: now)? been|was|were) (?:issued|processed|approved|completed|recorded|sent)\b"
    r"|\bwe(?: have|'ve)? (?:issued|processed|approved) (?:a |your |the )?refund\b|\bwe(?: have|'ve)? refunded\b",
    re.I)

def route(message):
    if SECURITY.search(message): return "security"
    if re.search(r"bill|charg|refund|invoice|payment", message,re.I): return "billing"
    if re.search(r"login|log in|password|mfa|sign.in|reset",message,re.I): return "login"
    if re.search(r"error|api|crash|slow|429|technical",message,re.I): return "technical"
    return "general"

def proposed_action(message, refund_eligible):
    """The application, not the model, decides whether a refund is proposed."""
    if refund_eligible and REFUND_INTENT.search(message) and not SECURITY.search(message):
        return "refund"
    return "none"

def submit(data: Submission, key: str):
    payload = data.model_dump_json()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT id,payload FROM tickets WHERE idem=?",(key,)).fetchone()
        if old:
            if old["payload"] != payload: raise ValueError("Idempotency key already used for different content")
            return old["id"]
        customer = c.execute("SELECT plan FROM customers WHERE id=?",(data.customer_id,)).fetchone()
        if not customer or customer["plan"] == UNVERIFIED_PLAN: raise ValueError("Unknown customer")
        tid = str(uuid.uuid4())
        c.execute("INSERT INTO tickets(id,idem,payload,state,created) VALUES(?,?,?,'new',?)",(tid,key,payload,time.time()))
    return tid

DEMO_REPLIES = {
    "billing": "I can help investigate the charge. Please provide the relevant order ID if it is missing. No refund has been issued.",
    "login": "Please use Forgot password on the sign-in page. Check spam if the reset email does not arrive. Do not share your password or one-time codes.",
    "technical": "Please share a request ID, timestamp, HTTP status, and sanitized reproduction steps. Do not include API keys.",
    "security": "Your report is being routed to security. Please share a sanitized description and timestamp, without credentials or secrets.",
    "general": "I need a little more information about your Nimbus support request. A support reviewer will triage this question.",
}
DEMO_SOURCES = {"billing":"refund","login":"login","technical":"technical","security":"security","general":"scope"}

def demo(context):
    r = route(context["ticket"]["message"])
    doc = next((d for d in context["documents"] if d["id"] == DEMO_SOURCES[r]), None)
    refund = context["proposed_action"] == "refund"
    reply = DEMO_REPLIES[r]
    if refund:
        order = context["order"]
        reply = (f"The order record confirms a duplicate settled charge of {order['amount_cents']/100:.2f} {order['currency']}. "
                 "The policy permits an eligible duplicate-charge refund within 30 days. "
                 "I have prepared a refund proposal for billing review. No refund has been issued.")
    if context["errors"]:
        reply = "Some required evidence is unavailable. A support reviewer must investigate before any action. No refund has been issued."
    cites = [{"source":doc["source"],"quote":doc["text"]}] if doc else []
    if doc: reply += f" [{doc['source']}]"
    draft = dict(route=r, reply=reply, citations=cites, action=context["proposed_action"],
                 needs_information=not refund, rationale="Deterministic offline fixture; not an LLM result.")
    return {"draft":draft, "crew":None}

def claim(ticket_id):
    """Take the run lease. Returns a run ID, or None when a review draft already exists."""
    run_id = str(uuid.uuid4())
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM tickets WHERE id=?",(ticket_id,)).fetchone()
        if not row: raise LookupError("Ticket not found")
        if row["state"] in ("pending_review","approved","rejected"): return None
        if row["state"] == "running" and row["lease"] > time.time(): raise ValueError("Ticket already running; retry after lease expires")
        c.execute("UPDATE tickets SET state='running',run_id=?,lease=?,error=NULL WHERE id=?",(run_id,time.time()+timeout()+15,ticket_id))
    db.event(ticket_id,run_id,"run_started",{})
    return run_id

def gather(ticket_id, run_id, payload, fault=None):
    tools = ScopedTools(ticket_id,run_id,fault)
    context = {"ticket":payload,"errors":[]}
    for name, fn, default in [("customer",tools.customer,None),("order",tools.order,None),("documents",tools.knowledge,[])]:
        try: context[name] = fn()
        except Exception as e:
            context[name] = default
            context["errors"].append(f"{name}: {type(e).__name__}")
    with db.connect() as c:
        status = refund_status(context["order"],c)
    if context["errors"]:
        failed = ", ".join(e.split(":")[0] for e in context["errors"])
        status = f"could_not_verify ({failed} lookup failed)"
    # The model explains this status; it is never asked to work out the reason itself.
    context["refund_status"] = status
    context["refund_eligible"] = status == "eligible"
    context["proposed_action"] = proposed_action(payload["message"], context["refund_eligible"])
    return context

def call_model(ticket_id, run_id, mode, context, deadline):
    if not os.getenv('GEMINI_API_KEY'):
        raise RuntimeError('GEMINI_API_KEY is missing. Set it in .env, restart the API, and retry this ticket.')
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp)/"result.json"
        env = dict(os.environ)
        # Explicit empty values also prevent dotenv from loading the credentials in the child.
        env.update(SUPPORT_OPERATOR_TOKEN="",SUPPORT_REVIEWER_TOKEN="")
        remaining = deadline - time.perf_counter()
        if remaining <= 0: raise TimeoutError("Workflow deadline exceeded during retrieval")
        request = json.dumps(dict(context=context,mode=mode,ticket=ticket_id,run=run_id))
        process = subprocess.run([sys.executable,"-m","support.worker",str(target)],input=request,
                                 text=True,capture_output=True,timeout=remaining,env=env)
        if process.returncode:
            with db.connect() as c:
                failure = c.execute("SELECT details FROM events WHERE ticket_id=? AND run_id=? AND kind='model_failure' ORDER BY id DESC LIMIT 1",
                                    (ticket_id,run_id)).fetchone()
            reason = json.loads(failure['details']).get('reason') if failure else 'unknown'
            raise RuntimeError(MESSAGES.get(reason, MESSAGES['unknown']))
        return json.loads(target.read_text(encoding="utf-8"))

def check(draft, context, crew):
    """Apply code-owned decisions to a model draft. Returns (draft, violations, warnings, model_proposal).

    Violations block approval. Warnings are shown to the reviewer but do not block.
    """
    message = context["ticket"]["message"]
    action = context["proposed_action"]
    violations, warnings = [], []
    model = {k: draft[k] for k in ("route","action","needs_information")}
    documents = {d["source"]:d for d in context["documents"]}
    if not draft["citations"]: violations.append("No supporting citation")
    for citation in draft["citations"]:
        if citation["source"] not in documents or citation["quote"] not in documents[citation["source"]]["text"]:
            violations.append("Citation source or excerpt is unsupported")
    if draft["action"] == "refund" and action != "refund":
        violations.append("Model proposed a refund that the evidence does not support")
    elif draft["action"] != action:
        warnings.append("Model did not propose the eligible refund; the application proposal was applied. Check the reply wording.")
    draft["action"] = action
    if REFUND_DONE_CLAIM.search(draft["reply"]):
        violations.append("Reply says a refund was issued or approved; only a reviewer can approve a refund")
    if action != "refund" and PROPOSAL_CLAIM.search(draft["reply"]):
        violations.append("Reply mentions a refund proposal that the application did not make")
    if action == "refund":
        if draft["route"] != "billing": warnings.append(f"Model routed an eligible refund to {draft['route']}; routed to billing.")
        if draft["needs_information"]: warnings.append("Model asked for more information although the refund evidence is complete.")
        draft["route"], draft["needs_information"] = "billing", False
    if SECURITY.search(message):
        draft["route"] = "security"
    if crew and not all(crew["review"][k] for k in ("policy_ok","citations_ok")):
        violations.append("Model reviewer flagged draft")
    return draft, violations, warnings, model

def execute(ticket_id, run_id, fault=None, started=None):
    start = started or time.perf_counter()
    model_invoked = False
    try:
        t = db.ticket(ticket_id)
        mode = t['payload']['mode']
        if mode == 'crew' and importlib.util.find_spec('crewai') is None:
            raise RuntimeError('CrewAI is not installed in the API Python environment. Install the project with the crew extra, restart the API, then retry this ticket.')
        context = gather(ticket_id, run_id, t["payload"], fault)
        if mode == "demo":
            output = demo(context)
        else:
            model_invoked = True
            output = call_model(ticket_id, run_id, mode, context, start + timeout())
        draft = Resolution.model_validate(output["draft"]).model_dump()
        draft, violations, warnings, model = check(draft, context, output["crew"])
        result = dict(draft=draft,evidence=context,crew=output["crew"],violations=violations,warnings=warnings,model_proposal=model)
        with db.connect() as c:
            changed = c.execute("UPDATE tickets SET state='pending_review',revision=revision+1,result=?,lease=NULL WHERE id=? AND run_id=? AND state='running'",
                                (json.dumps(result),ticket_id,run_id)).rowcount
        if not changed: raise ValueError("Run superseded")
        db.event(ticket_id,run_id,"run_completed",{"latency_ms":(time.perf_counter()-start)*1000,"proposal_violations":len(violations),
                                                   "model_action_agrees":model["action"] == draft["action"]})
    except Exception as e:
        error = "Model deadline exceeded; safe to retry" if isinstance(e,subprocess.TimeoutExpired) else str(e)[:400]
        with db.connect() as c:
            c.execute("UPDATE tickets SET state='failed',error=?,lease=NULL WHERE id=? AND run_id=? AND state='running'",(error,ticket_id,run_id))
        # model_invoked lets metrics tell a failed demo run (no usage) from a failed model run (usage possibly unreported).
        db.event(ticket_id,run_id,"run_failed",{"error":type(e).__name__,"model_invoked":model_invoked,
                                                "latency_ms":(time.perf_counter()-start)*1000})
    return db.ticket(ticket_id)

def run(ticket_id, fault=None):
    start = time.perf_counter()
    run_id = claim(ticket_id)
    if run_id is None: return db.ticket(ticket_id)
    return execute(ticket_id, run_id, fault, start)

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
        reviewer = "billing-reviewer" if result["draft"]["route"] == "billing" else "support-reviewer"
        c.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?)",
                  (ticket_id,decision.revision,decision.decision,decision.note,decision.corrected_reply,reviewer,time.time()))
        c.execute("UPDATE tickets SET state=? WHERE id=?",("approved" if decision.decision == "approve" else "rejected",ticket_id))
        c.execute("INSERT INTO events(ticket_id,run_id,kind,details,created) VALUES(?,?,?,?,?)",
                  (ticket_id,row["run_id"],"human_review",json.dumps({"decision":decision.decision,"override":bool(decision.corrected_reply)}),time.time()))
    return db.ticket(ticket_id)
