import json
import os
import time
from datetime import timedelta
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse
from support import db
from support.config import ROOT
from . import store
from .metrics import summary
from .models import StartCall, ConfirmEscalation, ClientMetric, OfferRequest

router = APIRouter()


def role_auth(authorization, role):
    from support.api import authorize
    authorize(authorization,role)


def caller_auth(sid, authorization):
    token = (authorization or "").removeprefix("Bearer ")
    if not store.authorized(sid,token):
        raise HTTPException(403,"Valid call capability required")


def inspect_auth(sid, authorization):
    import secrets
    token = (authorization or "").removeprefix("Bearer ")
    for role in ("OPERATOR","REVIEWER"):
        expected = os.getenv(f"SUPPORT_{role}_TOKEN","")
        if expected and secrets.compare_digest(token,expected): return
    caller_auth(sid,authorization)


def configuration():
    names = ("LIVEKIT_URL","LIVEKIT_API_KEY","LIVEKIT_API_SECRET","GEMINI_API_KEY")
    return {"configured":all(os.getenv(k) for k in names),"missing":[k for k in names if not os.getenv(k)],
            "model":os.getenv("GEMINI_LIVE_MODEL","gemini-3.1-flash-live-preview"),"transport":"LiveKit WebRTC"}


def room_token(s, human=False):
    from livekit import api
    if not configuration()["configured"]: raise HTTPException(503,"Voice credentials are not configured; see /voice and VOICE.md")
    identity = ("human-" if human else "caller-")+s["id"]
    ttl = min(600,max(1,int(s["expires"]-time.time())))
    token = (api.AccessToken(os.environ["LIVEKIT_API_KEY"],os.environ["LIVEKIT_API_SECRET"])
             .with_identity(identity).with_ttl(timedelta(seconds=ttl))
             .with_grants(api.VideoGrants(room_join=True,room=s["room"],can_publish=True,can_subscribe=True,
                                         can_publish_data=True,can_update_own_metadata=False,can_publish_sources=["microphone"]))
             .with_attributes({"support.role":"human" if human else "caller"}))
    if not human:
        token = token.with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name="nimbus-voice")]))
    return {"url":os.environ["LIVEKIT_URL"],"token":token.to_jwt(),"room":s["room"],"identity":identity,"session_id":s["id"]}


@router.get("/voice",include_in_schema=False)
def page(): return FileResponse(ROOT/"static/voice.html")


LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}


@router.get("/api/voice/config")
def config(request: Request):
    """Setup aid. Names of missing server settings are only shown to clients on this machine."""
    result = configuration()
    if not request.client or request.client.host not in LOCAL_CLIENTS:
        result.pop("missing")
    return result


@router.post("/api/voice/sessions")
def create(data: StartCall, authorization: str | None = Header(default=None), idempotency_key: str = Header(min_length=8,max_length=100)):
    role_auth(authorization,"operator")
    if not configuration()["configured"]: raise HTTPException(503,"Configure LiveKit and Gemini credentials before starting a call")
    s, token = store.create(data,idempotency_key)
    return {"session":store.public(s["id"]),"session_token":token}


@router.get("/api/voice/sessions")
def queue(authorization: str | None = Header(default=None)):
    role_auth(authorization,"reviewer")
    with db.connect() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM voice_sessions WHERE ticket_id IS NOT NULL ORDER BY created DESC LIMIT 50")]
    return [store.public(sid) for sid in ids]


@router.get("/api/voice/sessions/{sid}")
def inspect(sid: str, authorization: str | None = Header(default=None)):
    inspect_auth(sid,authorization)
    result = store.public(sid)
    with db.connect() as c:
        events = [dict(r,details=json.loads(r["details"])) for r in c.execute("SELECT * FROM voice_events WHERE session_id=? ORDER BY id",(sid,))]
    result["metrics"] = summary(events)
    return result


@router.post("/api/voice/sessions/{sid}/join")
def join(sid: str, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    s = store.get(sid)
    if s["state"] == "closed": raise HTTPException(409,"Call has ended")
    return room_token(s)


@router.post("/api/voice/sessions/{sid}/resume")
def resume(sid: str, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    return room_token(store.resume(sid))


@router.post("/api/voice/sessions/{sid}/offer")
def offer(sid: str, body: OfferRequest, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    return store.offer(sid,body.reason)


@router.post("/api/voice/sessions/{sid}/confirm")
def confirm(sid: str, body: ConfirmEscalation, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    return store.confirm(sid,body.offer_id,"authenticated_browser_button")


@router.post("/api/voice/sessions/{sid}/decline")
def decline(sid: str, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    store.clear_offer(sid)
    return {"ok":True}


@router.post("/api/voice/sessions/{sid}/metrics")
def metric(sid: str, body: ClientMetric, authorization: str | None = Header(default=None)):
    caller_auth(sid,authorization)
    store.event(sid,"client_metric",body.model_dump())
    return {"ok":True}


@router.post("/api/voice/sessions/{sid}/human-join")
def human_join(sid: str, authorization: str | None = Header(default=None)):
    role_auth(authorization,"reviewer")
    s = store.get(sid)
    if not s["ticket_id"] or s["state"] == "closed" or s["expires"] < time.time():
        raise HTTPException(409,"A confirmed, active escalation is required")
    store.event(sid,"human_join_authorized",{})
    return room_token(s,human=True)


@router.post("/api/voice/sessions/{sid}/end")
async def end(sid: str, authorization: str | None = Header(default=None)):
    inspect_auth(sid,authorization)
    s = store.get(sid)
    with db.connect() as c:
        c.execute("UPDATE voice_sessions SET state='closed',offer=NULL WHERE id=?",(sid,))
    store.event(sid,"call_ended",{})
    try:
        import asyncio
        from livekit import api
        async with api.LiveKitAPI() as livekit_api:
            await asyncio.wait_for(livekit_api.room.delete_room(api.DeleteRoomRequest(room=s["room"])),5)
    except Exception as exc:
        store.event(sid,"room_cleanup_pending",{"error":type(exc).__name__})
    return {"state":"closed"}
