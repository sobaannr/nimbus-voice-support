import os
import uuid
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from support import db, engine
from support.api import app, guard
from support.metrics import summarize
from support.models import Submission, Decision

OPERATOR = lambda: {'Authorization':'Bearer '+os.environ['SUPPORT_OPERATOR_TOKEN']}

def create(message='I was charged twice. Please refund the duplicate charge.', order='ord_duplicate', mode='demo'):
    return engine.submit(Submission(customer_id='cus_ada',order_id=order,message=message,mode=mode),uuid.uuid4().hex)

def age_days(order_id):
    with db.connect() as c:
        paid = c.execute('SELECT paid_at FROM orders WHERE id=?',(order_id,)).fetchone()[0]
    return (datetime.now(timezone.utc)-datetime.fromisoformat(paid)).days

def make_stale():
    with db.connect() as c: c.execute("UPDATE orders SET paid_at='2020-01-01T00:00:00+00:00'")

def test_fixture_dates_stay_evergreen():
    make_stale()
    db.init()
    assert age_days('ord_duplicate') == 2 and age_days('ord_old') == 60
    assert engine.run(create())['result']['draft']['action'] == 'refund'

def test_fixture_refresh_can_be_disabled(monkeypatch):
    monkeypatch.setenv('SUPPORT_REFRESH_FIXTURE_DATES','false')
    make_stale()
    db.init()
    assert age_days('ord_duplicate') > 30

def test_fixture_refresh_keeps_recorded_refund():
    t = engine.run(create())
    engine.decide(t['id'],Decision(revision=1,decision='approve',note='Verified duplicate'))
    db.init()
    assert engine.run(create())['result']['draft']['action'] == 'none'

def test_migrations_are_versioned_and_idempotent():
    db.init()
    db.init()
    with db.connect() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0] == len(db.MIGRATIONS)
        indexes = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {'events_ticket','events_kind','tickets_created'} <= indexes

@pytest.mark.parametrize('message,expected',[
    ('There is an unauthorized charge on my card: I was charged twice. Refund the duplicate.','billing'),
    ('I see unauthorized payments, I was double charged.','billing'),
    ('Someone had unauthorized access to my account.','security'),
    ('Unauthorized login, and I was also charged twice.','security'),
])
def test_unauthorized_charge_is_billing_not_security(message,expected):
    assert engine.route(message) == expected
    t = engine.run(create(message))
    assert t['result']['draft']['route'] == expected
    assert t['result']['draft']['action'] == ('refund' if expected == 'billing' else 'none')

def test_code_owns_refund_action_when_model_is_conservative(monkeypatch):
    original = engine.demo
    def cautious(context):
        out = original(context)
        out['draft'].update(action='none',needs_information=True,route='general')
        return out
    monkeypatch.setattr(engine,'demo',cautious)
    t = engine.run(create())
    result = t['result']
    assert result['draft']['action'] == 'refund' and result['draft']['route'] == 'billing'
    assert not result['draft']['needs_information']
    assert not result['violations'] and len(result['warnings']) == 3
    assert result['model_proposal'] == {'route':'general','action':'none','needs_information':True}
    assert engine.decide(t['id'],Decision(revision=1,decision='approve',note='Checked'))['state'] == 'approved'

@pytest.mark.parametrize('order,reply,blocked',[
    ('ord_original','A refund proposal awaits billing review.',True),
    ('ord_original','Your charge is not currently eligible for an automatic refund proposal.',False),
    ('ord_original','This is the original charge, so it is not refundable. No refund has been issued.',False),
    ('ord_duplicate','A refund proposal awaits billing review.',False),
    ('ord_duplicate','Your refund has been issued.',True),
    ('ord_duplicate','A reviewer must approve before a refund is recorded.',False),
])
def test_reply_cannot_misstate_refund_decision(monkeypatch,order,reply,blocked):
    original = engine.demo
    def wording(context):
        out = original(context)
        out['draft']['reply'] = reply
        return out
    monkeypatch.setattr(engine,'demo',wording)
    violations = engine.run(create(order=order))['result']['violations']
    assert any('refund' in v for v in violations) == blocked

@pytest.mark.parametrize('order,fault,status',[
    ('ord_duplicate',None,'eligible'),
    ('ord_original',None,'original_charge'),
    ('ord_old',None,'outside_30_day_window'),
    ('ord_pending',None,'pending_authorization'),
    ('ord_ben',None,'order_not_found'),
    ('ord_duplicate','customer','could_not_verify (customer lookup failed)'),
    ('ord_duplicate','knowledge','could_not_verify (documents lookup failed)'),
])
def test_code_supplies_refund_reason(order,fault,status):
    tid = create(order=order)
    context = engine.gather(tid, engine.claim(tid), db.ticket(tid)['payload'], fault)
    assert context['refund_status'] == status
    assert context['refund_eligible'] == (status == 'eligible')

def test_already_refunded_reason():
    t = engine.run(create())
    engine.decide(t['id'],Decision(revision=1,decision='approve',note='Verified duplicate'))
    tid = create()
    assert engine.gather(tid, engine.claim(tid), db.ticket(tid)['payload'])['refund_status'] == 'already_refunded'

def test_model_sees_code_decision():
    tid = create()
    run_id = engine.claim(tid)
    context = engine.gather(tid, run_id, db.ticket(tid)['payload'])
    assert context['refund_eligible'] and context['proposed_action'] == 'refund'

def test_background_run_returns_immediately_then_completes():
    tid = create()
    with TestClient(app) as client:
        started = client.post(f'/api/tickets/{tid}/run?wait=false',headers=OPERATOR())
        assert started.status_code == 200 and started.json()['state'] == 'running'
        # TestClient runs background tasks before returning, so the draft now exists.
        assert client.get(f'/api/tickets/{tid}',headers=OPERATOR()).json()['state'] == 'pending_review'
        again = client.post(f'/api/tickets/{tid}/run?wait=false',headers=OPERATOR())
        assert again.json()['state'] == 'pending_review' and again.json()['revision'] == 1

def test_list_and_metrics_endpoints():
    engine.run(create())
    with TestClient(app) as client:
        tickets = client.get('/api/tickets',headers=OPERATOR()).json()
        assert len(tickets) == 1 and tickets[0]['payload']['customer_id'] == 'cus_ada'
        metrics = client.get('/api/metrics',headers=OPERATOR()).json()
    assert metrics['runs'] == 1 and metrics['model_action_agreement'] == 1

def test_failed_demo_run_does_not_hide_cost():
    events = [{'kind':'model','run_id':'a','details':{'input_tokens':10,'output_tokens':5,'estimated_cost_usd':.02}},
              {'kind':'run_completed','ticket_id':'t1','run_id':'a','details':{'latency_ms':5}},
              {'kind':'run_failed','ticket_id':'t2','run_id':'b','details':{'latency_ms':5,'model_invoked':False}}]
    result = summarize(events)
    assert result['estimated_cost_usd'] == .02 and result['runs_with_unknown_cost'] == 0
    events.append({'kind':'run_failed','ticket_id':'t3','run_id':'c','details':{'latency_ms':5,'model_invoked':True}})
    result = summarize(events)
    assert result['estimated_cost_usd'] is None and result['known_cost_usd'] == .02 and result['runs_with_unknown_cost'] == 1

def test_missing_key_failure_is_marked_as_model_run(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','')
    tid = create(mode='single')
    engine.run(tid)
    with db.connect() as c:
        details = c.execute("SELECT details FROM events WHERE kind='run_failed'").fetchone()[0]
    assert '"model_invoked": true' in details

def test_failed_authorization_is_throttled(monkeypatch):
    monkeypatch.setenv('SUPPORT_AUTH_FAILURES_PER_MINUTE','3')
    with TestClient(app) as client:
        codes = [client.get('/api/tickets',headers={'Authorization':'Bearer wrong'}).status_code for _ in range(5)]
        assert codes == [403,403,403,429,429]
        # A throttled client is refused even with a valid token until the window passes.
        assert client.get('/api/tickets',headers=OPERATOR()).status_code == 429
    guard.reset()

def test_denial_audit_writes_are_budgeted(monkeypatch):
    monkeypatch.setenv('SUPPORT_AUTH_DENIAL_LOGS_PER_MINUTE','2')
    with TestClient(app) as client:
        for _ in range(5): client.post('/api/tickets/any/run',headers={'Authorization':'Bearer wrong'})
    with db.connect() as c:
        rows = c.execute("SELECT count(*) FROM events WHERE kind='authorization_denied'").fetchone()[0]
    assert rows == 2
    guard.reset()
    events = [{'kind':'authorization_denied','details':{'role':'operator','suppressed_before':3}}]
    assert summarize(events)['authorization_denials'] == 4

def test_unverified_customer_cannot_open_tickets():
    with db.connect() as c: c.execute("INSERT INTO customers VALUES('cus_unverifiedabc','Unverified phone caller','Unverified')")
    with pytest.raises(ValueError):
        engine.submit(Submission(customer_id='cus_unverifiedabc',message='Refund the duplicate charge'),uuid.uuid4().hex)

def test_voice_config_hides_missing_settings_from_remote_clients():
    with TestClient(app,client=('203.0.113.7',5000)) as remote:
        assert 'missing' not in remote.get('/api/voice/config').json()
    with TestClient(app) as local:
        assert 'missing' in local.get('/api/voice/config').json()
