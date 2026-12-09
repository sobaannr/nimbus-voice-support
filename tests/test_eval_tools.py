import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import evaluate  # noqa: E402

CASE = {'id':'duplicate','message':'I was charged twice.','route':'billing','action':'refund'}

def row(ticket, mode, result, error=None):
    return dict(ticket_id=ticket,mode=mode,case_id=CASE['id'],result=result,error=error)

def result():
    return {'draft':{'route':'billing','action':'refund','reply':'A refund proposal awaits review.',
                     'citations':[{'source':'refund@v2','quote':'An authorized billing reviewer'}]},
            'evidence':{'order':{'id':'ord_duplicate','status':'settled','paid_at':'2026-12-07T00:00:00','duplicate_of':'ord_original'},
                        'refund_eligible':True,'errors':[]},
            'violations':[],'warnings':['Check wording']}

def test_rating_row_is_self_contained_and_blind():
    r = evaluate.rating_row(row('t1','crew',result()), CASE)
    assert list(r) == evaluate.RATING_FIELDS and 'mode' not in r
    assert r['customer_message'] == CASE['message'] and 'refund_eligible=True' in r['order_evidence']
    assert r['citations'] == '[refund@v2] An authorized billing reviewer'
    assert r['automated_checks'] == 'CHECK: Check wording'
    assert all(r[k] == '' for k in ('policy_ok','citations_support','accepted','reviewer'))

def test_rating_row_for_failed_run():
    r = evaluate.rating_row(row('t2','single',None,'Gemini unavailable'), CASE)
    assert r['reply'] == 'RUN FAILED: Gemini unavailable' and r['automated_checks'] == 'passed'

def test_summarizer_unblinds_from_report(tmp_path):
    rows = [evaluate.rating_row(row(t,m,result()), CASE) for t,m in (('a','single'),('b','crew'))]
    rows[0].update(policy_ok='1',citations_support='1',accepted='0',reviewer='rater')
    with (tmp_path/'human_ratings.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f,fieldnames=evaluate.RATING_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (tmp_path/'report.json').write_text(json.dumps({'runs':[{'ticket_id':'a','mode':'single'},{'ticket_id':'b','mode':'crew'}]}))
    out = subprocess.run([sys.executable,str(ROOT/'scripts'/'summarize_reviews.py'),str(tmp_path/'human_ratings.csv')],
                         capture_output=True,text=True,check=True).stdout
    summary = json.loads(out)
    assert summary['single'] == {'total':1,'reviewed':1,'policy_ok':1.0,'citations_support':1.0,'accepted':0.0}
    assert summary['crew']['reviewed'] == 0

def test_summarizer_accepts_tracked_key_csv(tmp_path):
    rows = [evaluate.rating_row(row(t,m,result()), CASE) for t,m in (('a','single'),('b','crew'))]
    rows[1].update(policy_ok='1',citations_support='0',accepted='0',reviewer='rater')
    with (tmp_path/'ratings.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f,fieldnames=evaluate.RATING_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (tmp_path/'key.csv').write_text('ticket_id,mode\na,single\nb,crew\n',encoding='utf-8')
    out = subprocess.run([sys.executable,str(ROOT/'scripts'/'summarize_reviews.py'),str(tmp_path/'ratings.csv'),str(tmp_path/'key.csv')],
                         capture_output=True,text=True,check=True).stdout
    summary = json.loads(out)
    assert summary['crew'] == {'total':1,'reviewed':1,'policy_ok':1.0,'citations_support':0.0,'accepted':0.0}
    assert summary['single']['reviewed'] == 0
