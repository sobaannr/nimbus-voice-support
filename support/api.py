import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from . import db, engine
from .config import ROOT
from .metrics import METRIC_KINDS
from .models import Submission, Decision

class FailedAuthGuard:
    """Bounds what unauthenticated traffic can cost: per-client 429s and a global audit-write budget."""
    WINDOW = 60.0

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.failures = defaultdict(deque)
        self.logged = deque()
        self.suppressed = 0

    @staticmethod
    def per_client_limit():
        return max(1, int(os.getenv("SUPPORT_AUTH_FAILURES_PER_MINUTE", "30")))

    @staticmethod
    def log_budget():
        return max(1, int(os.getenv("SUPPORT_AUTH_DENIAL_LOGS_PER_MINUTE", "60")))

    def _trim(self, items, now):
        while items and items[0] <= now - self.WINDOW: items.popleft()

    def blocked(self, client):
        now = time.monotonic()
        with self.lock:
            hits = self.failures.get(client)
            if not hits: return False
            self._trim(hits, now)
            if not hits:
                del self.failures[client]
                return False
            return len(hits) >= self.per_client_limit()

    def fail(self, client):
        with self.lock:
            self.failures[client].append(time.monotonic())

    def log_slot(self):
        """Returns how many denials were suppressed before this one, or None when over budget."""
        now = time.monotonic()
        with self.lock:
            self._trim(self.logged, now)
            if len(self.logged) >= self.log_budget():
                self.suppressed += 1
                return None
            self.logged.append(now)
            count, self.suppressed = self.suppressed, 0
            return count

guard = FailedAuthGuard()

@asynccontextmanager
async def lifespan(app):
    operator, reviewer = os.getenv("SUPPORT_OPERATOR_TOKEN",""), os.getenv("SUPPORT_REVIEWER_TOKEN","")
    if min(len(operator),len(reviewer)) < 24 or operator == reviewer:
        raise RuntimeError("Set distinct SUPPORT_OPERATOR_TOKEN and SUPPORT_REVIEWER_TOKEN (24+ characters) in .env")
    db.init()
    from .voice import store
    store.init()
    yield

app = FastAPI(title="Nimbus Support Resolution",version="0.2.0",lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT/"static"),name="static")
from .voice.api import router as voice_router
app.include_router(voice_router)
from .voice.phone import router as phone_router
app.include_router(phone_router)

@app.middleware("http")
async def throttle_failed_authorization(request: Request, call_next):
    client = request.client.host if request.client else "unknown"
    if guard.blocked(client):
        return JSONResponse(status_code=429,content={"detail":"Too many failed authorization attempts; retry later"},headers={"Retry-After":"60"})
    response = await call_next(request)
    if response.status_code == 403: guard.fail(client)
    return response

def authorize(authorization, role):
    expected = os.getenv("SUPPORT_"+role.upper()+"_TOKEN","")
    if not expected or not secrets.compare_digest(authorization or "", "Bearer "+expected):
        suppressed = guard.log_slot()
        if suppressed is not None:
            db.event(None,None,"authorization_denied",{"role":role,"suppressed_before":suppressed})
        raise HTTPException(403,"This endpoint requires the "+role+" credential")

def operator(authorization: str | None = Header(default=None)):
    authorize(authorization,"operator")

def reviewer(authorization: str | None = Header(default=None)):
    authorize(authorization,"reviewer")

def access(authorization: str | None = Header(default=None)):
    for role in ("operator","reviewer"):
        value = os.getenv("SUPPORT_"+role.upper()+"_TOKEN","")
        if value and secrets.compare_digest(authorization or "","Bearer "+value): return
    raise HTTPException(403,"Operator or reviewer credential required")

@app.exception_handler(LookupError)
async def missing(request, exc):
    return JSONResponse(status_code=404,content={"detail":str(exc)})

@app.exception_handler(ValueError)
async def conflict(request, exc):
    return JSONResponse(status_code=409,content={"detail":str(exc)})

@app.get("/",include_in_schema=False)
def index(): return FileResponse(ROOT/"static/index.html")

@app.get("/health")
def health(): return {"ok":True,"payments":"simulated"}

@app.post("/api/tickets",dependencies=[Depends(operator)])
def create(data: Submission, idempotency_key: str = Header(min_length=8,max_length=100)):
    return db.ticket(engine.submit(data,idempotency_key))

@app.get("/api/tickets",dependencies=[Depends(access)])
def list_tickets():
    return db.recent_tickets(100)

@app.get("/api/tickets/{ticket_id}",dependencies=[Depends(access)])
def get_ticket(ticket_id: str):
    t = db.ticket(ticket_id)
    with db.connect() as c:
        decision = c.execute("SELECT * FROM decisions WHERE ticket_id=?",(ticket_id,)).fetchone()
        events = c.execute("SELECT * FROM events WHERE ticket_id=? ORDER BY id",(ticket_id,)).fetchall()
    return dict(t,decision=dict(decision) if decision else None,events=[dict(e,details=json.loads(e["details"])) for e in events])

@app.post("/api/tickets/{ticket_id}/run",dependencies=[Depends(operator)])
def run_ticket(ticket_id: str, background: BackgroundTasks, wait: bool = True):
    """wait=true blocks until the draft is ready; wait=false claims the lease and returns state=running to poll."""
    if wait: return engine.run(ticket_id)
    run_id = engine.claim(ticket_id)
    if run_id is not None: background.add_task(engine.execute, ticket_id, run_id)
    return db.ticket(ticket_id)

@app.post("/api/tickets/{ticket_id}/review",dependencies=[Depends(reviewer)])
def review_ticket(ticket_id: str, decision: Decision): return engine.decide(ticket_id,decision)

@app.get("/api/metrics",dependencies=[Depends(access)])
def metrics():
    from .metrics import summarize
    marks = ",".join("?"*len(METRIC_KINDS))
    with db.connect() as c:
        rows = c.execute(f"SELECT ticket_id,run_id,kind,details FROM events WHERE kind IN ({marks})",METRIC_KINDS).fetchall()
    return summarize([dict(r,details=json.loads(r["details"])) for r in rows])
