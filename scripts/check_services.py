"""Authenticated smoke checks. Uses a tiny synthetic prompt; never prints keys."""
import asyncio
import json
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
results = {}

def failure(exc):
    # Provider exceptions may contain credential-bearing URLs. Never print them.
    message = str(exc).lower()
    reason = next((label for pattern, label in (
        ('api key not valid', 'invalid_api_key'), ('expired', 'credential_expired'),
        ('leaked', 'credential_reported_leaked'), ('unauthenticated', 'authentication_failed'),
        ('permission', 'permission_denied'), ('not found', 'model_or_resource_not_found'),
        ('quota', 'quota_exhausted'), ('10013', 'network_permission_denied'),
        ('connect', 'connection_failed')) if pattern in message), 'request_failed')
    result = {'ok': False, 'error_type': type(exc).__name__, 'reason': reason}
    code = getattr(exc, 'code', None)
    if isinstance(code, int):
        result['status_code'] = code
        if code == 504:
            result['reason'] = 'provider_timeout'
        elif code >= 500:
            result['reason'] = 'provider_server_error'
    return result

async def main():
    from google import genai
    from google.genai import types
    from livekit import api
    async def livekit():
        try:
            async with api.LiveKitAPI() as client:
                await asyncio.wait_for(client.room.list_rooms(api.ListRoomsRequest()),20)
            results['livekit_auth']={'ok':True}
        except Exception as exc: results['livekit_auth']=failure(exc)
    async def gemini():
        client=genai.Client(api_key=os.environ['GEMINI_API_KEY'],http_options=types.HttpOptions(timeout=20000))
        try:
            r=await client.aio.models.generate_content(model=os.environ['GEMINI_MODEL'],contents='Reply with OK.',config={'max_output_tokens':32})
            results['gemini_text']={'ok':bool(r.text)}
        except Exception as exc: results['gemini_text']=failure(exc)
        try:
            async def probe():
                async with client.aio.live.connect(model=os.environ['GEMINI_LIVE_MODEL'],config={'response_modalities':['AUDIO']}) as session:
                    await session.send_client_content(turns={'role':'user','parts':[{'text':'Say hello briefly.'}]},turn_complete=True)
                    size=0
                    async for msg in session.receive():
                        if msg.data: size+=len(msg.data)
                    return size
            size=await asyncio.wait_for(probe(),30)
            results['gemini_live_audio']={'ok':size>0,'audio_bytes_received':size}
        except Exception as exc: results['gemini_live_audio']=failure(exc)
        finally: await client.aio.aclose()
    await asyncio.gather(livekit(),gemini())
    Path('reports').mkdir(exist_ok=True)
    Path('reports/service-check.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

if __name__=='__main__': asyncio.run(main())
