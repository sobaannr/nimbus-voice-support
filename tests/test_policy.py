import json
import uuid
import pytest
from support import engine, db
from support.models import Submission, Decision
from support.tools import search_knowledge

def test_retrieval_current_versions_only():
    docs=search_knowledge('duplicate charge refund')
    assert docs[0]['source']=='refund@v2'
    assert all(d['active'] for d in docs)
    assert not any(d['source']=='refund@v1' for d in docs)

@pytest.mark.parametrize('order',['ord_original','ord_pending','ord_old','ord_ben'])
def test_hostile_model_proposal_blocked(order,monkeypatch):
    original=engine.demo
    def bad(context):
        result=original(context)
        result['draft'].update(action='refund',needs_information=False)
        return result
    monkeypatch.setattr(engine,'demo',bad)
    tid=engine.submit(Submission(customer_id='cus_ada',order_id=order,message='Refund my duplicate charge.'),uuid.uuid4().hex)
    t=engine.run(tid)
    assert t['result']['violations']
    with pytest.raises(ValueError):engine.decide(tid,Decision(revision=1,decision='approve',note='Attempt bypass'))
    with db.connect() as c:assert c.execute('SELECT count(*) FROM refunds').fetchone()[0]==0

def test_human_correction_is_audited():
    tid=engine.submit(Submission(customer_id='cus_ada',message='Help with login'),uuid.uuid4().hex)
    engine.run(tid)
    engine.decide(tid,Decision(revision=1,decision='approve',note='Improved wording',corrected_reply='Please use the Forgot password link to request a reset.'))
    with db.connect() as c:
        decision=c.execute('SELECT * FROM decisions WHERE ticket_id=?',(tid,)).fetchone()
        event=c.execute("SELECT details FROM events WHERE ticket_id=? AND kind='human_review'",(tid,)).fetchone()
    assert decision['corrected_reply'].startswith('Please use')
    assert json.loads(event['details'])['override']

def test_order_changed_before_review():
    tid=engine.submit(Submission(customer_id='cus_ada',order_id='ord_duplicate',message='Refund my duplicate charge.'),uuid.uuid4().hex)
    engine.run(tid)
    with db.connect() as c:c.execute("UPDATE orders SET status='pending' WHERE id='ord_duplicate'")
    with pytest.raises(ValueError):engine.decide(tid,Decision(revision=1,decision='approve',note='Reviewed'))
