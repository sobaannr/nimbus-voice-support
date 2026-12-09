from types import SimpleNamespace
import json
import pytest
from support import db, llm
from support.models import Classification

def test_gemini_structured_usage(monkeypatch):
    from google import genai
    calls=[]
    class FakeClient:
        def __init__(self,**kwargs): self.models=self
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def generate_content(self,**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text='{"route":"billing","reason":"Duplicate charge"}',usage_metadata=SimpleNamespace(prompt_token_count=100,candidates_token_count=20,thoughts_token_count=10))
    monkeypatch.setattr(genai,'Client',FakeClient)
    monkeypatch.setenv('GEMINI_API_KEY','test-key-not-real')
    monkeypatch.setenv('GEMINI_INPUT_PRICE','1')
    monkeypatch.setenv('GEMINI_OUTPUT_PRICE','2')
    output=llm.generate('classify',Classification,'test','run')
    assert output.route=='billing'
    assert calls[0]['config'].response_json_schema == Classification.model_json_schema()
    with db.connect() as c:
        event=json.loads(c.execute("SELECT details FROM events WHERE kind='model'").fetchone()[0])
    assert event['input_tokens']==100
    assert event['output_tokens']==30
    assert event['estimated_cost_usd']==pytest.approx(.00016)

def test_malformed_model_response_is_audited(monkeypatch):
    from google import genai
    class FakeClient:
        def __init__(self,**kwargs): self.models=self
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def generate_content(self,**kwargs): return SimpleNamespace(text='not json',usage_metadata=None)
    monkeypatch.setattr(genai,'Client',FakeClient)
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    with pytest.raises(ValueError):llm.generate('classify',Classification,'test','run')
    with db.connect() as c: assert c.execute("SELECT count(*) FROM events WHERE kind='model_failure'").fetchone()[0]==1

def test_validation_failure_records_fields_not_content(monkeypatch):
    from google import genai
    class FakeClient:
        def __init__(self,**kwargs): self.models=self
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def generate_content(self,**kwargs): return SimpleNamespace(text='{"route":"refunds-secret-text","reason":"x"}',usage_metadata=None)
    monkeypatch.setattr(genai,'Client',FakeClient)
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    with pytest.raises(ValueError):llm.generate('classify',Classification,'test','run')
    with db.connect() as c: details=c.execute("SELECT details FROM events WHERE kind='model_failure'").fetchone()[0]
    assert json.loads(details)['validation_errors']==[{'loc':'route','type':'literal_error'}]
    assert 'refunds-secret-text' not in details

@pytest.mark.parametrize('code,failures,expected_calls',[(503,2,3),(504,3,3),(403,1,1),(429,1,1)])
def test_provider_retry_policy(monkeypatch,code,failures,expected_calls):
    from google import genai
    calls=[]
    delays=[]
    class ProviderError(Exception): pass
    class FakeClient:
        def __init__(self,**kwargs):
            assert kwargs['http_options'].retry_options.attempts==1
            self.models=self
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def generate_content(self,**kwargs):
            calls.append(kwargs)
            if len(calls)<=failures:
                error=ProviderError('sensitive-provider-url-and-secret')
                error.code=code
                raise error
            return SimpleNamespace(text='{"route":"billing","reason":"Duplicate charge"}',usage_metadata=None)
    monkeypatch.setattr(genai,'Client',FakeClient)
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    monkeypatch.setattr(llm.time,'sleep',delays.append)
    if code==503:
        assert llm.generate('classify',Classification,'test','run').route=='billing'
    else:
        with pytest.raises(ProviderError):llm.generate('classify',Classification,'test','run')
    assert len(calls)==expected_calls
    assert delays==([1,2] if expected_calls==3 else [])
    with db.connect() as c:
        events=c.execute('SELECT kind,details FROM events').fetchall()
    assert all('sensitive-provider' not in row['details'] for row in events)
    failed=[json.loads(row['details']) for row in events if row['kind']=='model_failure']
    assert len(failed)==min(failures,expected_calls)
    assert failed[-1]['status_code']==code

def test_worker_failure_shows_safe_provider_diagnosis(monkeypatch):
    from support import engine
    from support.models import Submission
    monkeypatch.setenv('GEMINI_API_KEY','fake')
    def failed_worker(*args,**kwargs):
        req=json.loads(kwargs['input'])
        db.event(req['ticket'],req['run'],'model_failure',{'reason':'temporary','status_code':503})
        return SimpleNamespace(returncode=1,stderr='secret provider details')
    monkeypatch.setattr(engine.subprocess,'run',failed_worker)
    tid=engine.submit(Submission(customer_id='cus_ada',message='Duplicate charge',mode='single'),'retry-diagnosis')
    result=engine.run(tid)
    assert result['state']=='failed'
    assert 'temporarily unavailable' in result['error']
    assert 'secret' not in result['error']
    with db.connect() as c: assert c.execute('SELECT count(*) FROM refunds').fetchone()[0]==0
