import pytest
pytest.importorskip('twilio')
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator
from support.api import app

def signed(monkeypatch,path,data):
    monkeypatch.setenv('VOICE_ENABLE_PHONE','true')
    monkeypatch.setenv('VOICE_PUBLIC_BASE_URL','https://support.example.test')
    monkeypatch.setenv('TWILIO_AUTH_TOKEN','test-token')
    signature=RequestValidator('test-token').compute_signature('https://support.example.test'+path,data)
    return TestClient(app).post(path,data=data,headers={'X-Twilio-Signature':signature})

def test_consent_and_signature(monkeypatch):
    path='/api/voice/twilio/inbound'
    response=signed(monkeypatch,path,{'CallSid':'CA-test'})
    assert response.status_code==200
    assert '<Gather' in response.text and '<Sip' not in response.text
    assert TestClient(app).post(path,data={'CallSid':'CA-test'}).status_code==403

def test_fixed_destination(monkeypatch):
    monkeypatch.setenv('VOICE_LIVEKIT_SIP_URI','sip:configured.example.test')
    monkeypatch.setenv('VOICE_SIP_USERNAME','test-user')
    monkeypatch.setenv('VOICE_SIP_PASSWORD','test-pass')
    path='/api/voice/twilio/consent'
    response=signed(monkeypatch,path,{'Digits':'1','To':'sip:attacker.example.test'})
    assert response.status_code==200
    assert 'configured.example.test' in response.text and 'attacker' not in response.text
    assert '<Sip' not in signed(monkeypatch,path,{'Digits':'9'}).text

def test_disabled(monkeypatch):
    monkeypatch.setenv('VOICE_ENABLE_PHONE','false')
    assert TestClient(app).post('/api/voice/twilio/inbound').status_code==404
