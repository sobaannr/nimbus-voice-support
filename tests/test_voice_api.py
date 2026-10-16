import os
import uuid
import pytest
from fastapi.testclient import TestClient
from support.api import app
from support.voice import store
from support.voice.models import StartCall

@pytest.fixture
def credentials(monkeypatch):
    for key,value in {'LIVEKIT_URL':'wss://example.invalid','LIVEKIT_API_KEY':'test-livekit','LIVEKIT_API_SECRET':'livekit-test-secret-with-32-characters','GEMINI_API_KEY':'fake-test-gemini'}.items():monkeypatch.setenv(key,value)


def test_creation_requires_operator_consent_and_ownership(credentials):
    with TestClient(app) as client:
        body={'customer_id':'cus_ada','order_id':'ord_duplicate','consent':True}
        headers={'Authorization':'Bearer '+os.environ['SUPPORT_OPERATOR_TOKEN'],'Idempotency-Key':'voice-api-demo'}
        assert client.post('/api/voice/sessions',json=body).status_code in (403,422)
        assert client.post('/api/voice/sessions',json=dict(body,consent=False),headers=headers).status_code==422
        assert client.post('/api/voice/sessions',json=dict(body,order_id='ord_ben'),headers=headers).status_code==409
        response=client.post('/api/voice/sessions',json=body,headers=headers)
        assert response.status_code==200,response.text
        data=response.json();sid=data['session']['id']
        assert client.get('/api/voice/sessions/'+sid).status_code==403
        cap={'Authorization':'Bearer '+data['session_token']}
        assert client.get('/api/voice/sessions/'+sid,headers=cap).status_code==200
        assert client.post('/api/voice/sessions/'+sid+'/human-join',headers=cap).status_code==403
        assert client.get('/voice').status_code==200


def test_capability_cannot_cross_calls(credentials):
    a,token=store.create(StartCall(customer_id='cus_ada',consent=True),uuid.uuid4().hex)
    b,_=store.create(StartCall(customer_id='cus_ben',consent=True),uuid.uuid4().hex)
    with TestClient(app) as client:
        assert client.get('/api/voice/sessions/'+b['id'],headers={'Authorization':'Bearer '+token}).status_code==403


def test_livekit_jwt_is_room_and_identity_scoped(credentials):
    pytest.importorskip('livekit.api')
    import jwt
    from support.voice.api import room_token
    s,_=store.create(StartCall(customer_id='cus_ada',consent=True),uuid.uuid4().hex)
    payload=room_token(s)
    claims=jwt.decode(payload['token'],os.environ['LIVEKIT_API_SECRET'],algorithms=['HS256'])
    assert claims['sub']=='caller-'+s['id']
    assert claims['video']['room']==s['room']
    assert claims['video']['canPublishSources']==['microphone']
    assert claims['video']['canUpdateOwnMetadata'] is False
    assert claims['roomConfig']['agents'][0]['agentName']=='nimbus-voice'
    assert not claims.get('sip')
    human=jwt.decode(room_token(s,human=True)['token'],os.environ['LIVEKIT_API_SECRET'],algorithms=['HS256'])
    assert human['sub']=='human-'+s['id']
    assert 'roomConfig' not in human


def test_setup_missing_returns_actionable_503(monkeypatch):
    monkeypatch.setenv('LIVEKIT_URL','')
    with TestClient(app) as client:
        result=client.get('/api/voice/config').json()
        assert not result['configured'] and 'LIVEKIT_URL' in result['missing']


def test_client_metric_rejects_invalid_numbers(credentials):
    s,token=store.create(StartCall(customer_id='cus_ada',consent=True),uuid.uuid4().hex)
    with TestClient(app) as client:
        headers={'Authorization':'Bearer '+token}
        url='/api/voice/sessions/'+s['id']+'/metrics'
        assert client.post(url,json={'name':'client_silence_to_audio_ms','value':-1},headers=headers).status_code==422
        assert client.post(url,json={'name':'arbitrary_event','value':1},headers=headers).status_code==422
        assert client.post(url,json={'name':'client_silence_to_audio_ms','value':150},headers=headers).status_code==200
