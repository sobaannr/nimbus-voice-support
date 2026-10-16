"""Optional Twilio consent gateway. No account lookup from caller ID."""
import os
import xml.etree.ElementTree as ET
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import Response

router = APIRouter()


async def verified_form(request: Request):
    if os.getenv("VOICE_ENABLE_PHONE","false").lower() != "true": raise HTTPException(404,"Phone access disabled")
    auth = os.getenv("TWILIO_AUTH_TOKEN","")
    base = os.getenv("VOICE_PUBLIC_BASE_URL","").rstrip("/")
    if not auth or not base.startswith("https://"): raise HTTPException(503,"Configure Twilio authentication and the public HTTPS origin")
    if request.url.query: raise HTTPException(400,"Webhook query strings are not supported")
    from twilio.request_validator import RequestValidator
    form = await request.form()
    url = base+request.url.path
    if not RequestValidator(auth).validate(url,form,request.headers.get("X-Twilio-Signature","")):
        raise HTTPException(403,"Invalid Twilio signature")
    return form


def xml(root):
    return Response(ET.tostring(root,encoding="unicode"),media_type="application/xml")


@router.post("/api/voice/twilio/inbound")
async def inbound(request: Request):
    await verified_form(request)
    root=ET.Element("Response")
    gather=ET.SubElement(root,"Gather",numDigits="1",action="/api/voice/twilio/consent",method="POST",timeout="8")
    ET.SubElement(gather,"Say").text=("Welcome to Nimbus support. Our AI uses LiveKit and Google Gemini to process live audio. "
        "Transcripts are stored for support review. Press 1 to consent and speak with the AI. Press 2 to request a human instead.")
    ET.SubElement(root,"Say").text="No selection received. Please call again when you are ready."
    ET.SubElement(root,"Hangup")
    return xml(root)


@router.post("/api/voice/twilio/consent")
async def consent(request: Request):
    form=await verified_form(request)
    root=ET.Element("Response")
    digit=form.get("Digits")
    if digit=="1":
        uri=os.getenv("VOICE_LIVEKIT_SIP_URI","")
        username,password=os.getenv("VOICE_SIP_USERNAME",""),os.getenv("VOICE_SIP_PASSWORD","")
        if not uri.startswith("sip:") or not username or not password: raise HTTPException(503,"Configure the authenticated LiveKit SIP trunk")
        dial=ET.SubElement(root,"Dial")
        ET.SubElement(dial,"Sip",username=username,password=password).text=uri
    elif digit=="2" and os.getenv("VOICE_HUMAN_PHONE_NUMBER"):
        dial=ET.SubElement(root,"Dial")
        ET.SubElement(dial,"Number").text=os.environ["VOICE_HUMAN_PHONE_NUMBER"]
    else:
        ET.SubElement(root,"Say").text="AI access was not enabled. Human telephone support is currently unavailable. Please use our support website."
        ET.SubElement(root,"Hangup")
    return xml(root)
