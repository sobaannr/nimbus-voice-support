import pytest
from support import llm
from support.models import Classification, Resolution, Review

def test_missing_crew_dependency_has_actionable_error(monkeypatch):
    from support import engine
    from support.models import Submission
    monkeypatch.setattr(engine.importlib.util, 'find_spec', lambda name: None)
    tid=engine.submit(Submission(customer_id='cus_ada',message='My account was hacked',mode='crew'),'missing-crew-test')
    result=engine.run(tid)
    assert result['state']=='failed'
    assert 'CrewAI is not installed' in result['error']

def test_actual_crewai_sequential_with_fake_gemini(monkeypatch):
    pytest.importorskip('crewai')
    calls=[]
    def fake(prompt,schema,ticket,run):
        calls.append(schema.__name__)
        if schema is Classification: return Classification(route='billing',reason='Duplicate charge')
        if schema is Review: return Review(policy_ok=True,citations_ok=True,notes='Checked policy')
        return Resolution(route='billing',reply='A billing reviewer must approve the proposed refund.',citations=[{'source':'refund@v2','quote':'An authorized billing reviewer'}],action='refund',needs_information=False,rationale='Eligible duplicate')
    monkeypatch.setattr(llm,'generate',fake)
    draft,review=llm.solve({'ticket':{'message':'Duplicate charge'}},'crew','test','run')
    assert draft['route']=='billing'
    assert review['review']['policy_ok']
    assert calls==['Classification','Resolution','Review']
