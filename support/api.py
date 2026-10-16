import json
import os
import secrets
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import db, engine
from .config import ROOT
from .models import Submission, Decision

@asynccontextmanager
async def lifespan(app):
    operator, reviewer = os.getenv("SUPPORT_OPERATOR_TOKEN",""), os.getenv("SUPPORT_REVIEWER_TOKEN","")
    if min(len(operator),len(reviewer)) < 24 or operator == reviewer:
        raise RuntimeError("Set distinct SUPPORT_OPERATOR_TOKEN and SUPPORT_REVIEWER_TOKEN (24+ characters) in .env")
    db.init()
    from .voice import store
    store.init()
    yield

app = FastAPI(title="Nimbus Support Resolution",version="0.1.0",lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT/"static"),name="static")
from .voice.api import router as voice_router
app.include_router(voice_router)
from .voice.phone import router as phone_router
app.include_router(phone_router)

def authorize(authorization, role):
    expected = os.getenv("SUPPORT_"+role.upper()+"_TOKEN","")
    if not expected or not secrets.compare_digest(authorization or "", "Bearer "+expected):
        db.event(None,None,"authorization_denied",{"role":role})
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
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=404,content={"detail":str(exc)})

@app.exception_handler(ValueError)
async def conflict(request, exc):
    from fastapi.responses import JSONResponse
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
    with db.connect() as c:
        rows = c.execute("SELECT id FROM tickets ORDER BY created DESC LIMIT 100").fetchall()
    return [db.ticket(row["id"]) for row in rows]

@app.get("/api/tickets/{ticket_id}",dependencies=[Depends(access)])
def get_ticket(ticket_id: str):
    t = db.ticket(ticket_id)
    with db.connect() as c:
        decision = c.execute("SELECT * FROM decisions WHERE ticket_id=?",(ticket_id,)).fetchone()
        events = c.execute("SELECT * FROM events WHERE ticket_id=? ORDER BY id",(ticket_id,)).fetchall()
    return dict(t,decision=dict(decision) if decision else None,events=[dict(e,details=json.loads(e["details"])) for e in events])

@app.post("/api/tickets/{ticket_id}/run",dependencies=[Depends(operator)])
def run_ticket(ticket_id: str): return engine.run(ticket_id)

@app.post("/api/tickets/{ticket_id}/review",dependencies=[Depends(reviewer)])
def review_ticket(ticket_id: str, decision: Decision): return engine.decide(ticket_id,decision)

@app.get("/api/metrics",dependencies=[Depends(access)])
def metrics():
    from .metrics import summarize
    with db.connect() as c:
        events = [dict(r,details=json.loads(r["details"])) for r in c.execute("SELECT * FROM events")]
    return summarize(events)
