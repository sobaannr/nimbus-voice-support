"""Paired evaluation runner; default demo is not an LLM quality benchmark."""
import argparse
import csv
import json
import os
import time
import uuid
from pathlib import Path
from fastapi.testclient import TestClient
from support import db, engine
from support.models import Submission
from support.metrics import summarize

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--modes',nargs='+',choices=['demo','single','crew'],default=['demo'])
    parser.add_argument('--repeats',type=int,default=1)
    args = parser.parse_args()
    if args.repeats < 1: parser.error('--repeats must be at least 1')
    if len(set(args.modes)) != len(args.modes): parser.error('Choose each mode only once')
    folder = Path('reports')/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    folder.mkdir(parents=True)
    cases = json.loads(Path('evals/cases.json').read_text())
    rows, ratings, summaries = [], [], {}
    for mode in args.modes:
        os.environ['SUPPORT_DB'] = str((folder/(mode+'.db')).resolve())
        # Use isolated credentials for evaluation.
        os.environ['SUPPORT_OPERATOR_TOKEN'] = uuid.uuid4().hex
        os.environ['SUPPORT_REVIEWER_TOKEN'] = uuid.uuid4().hex
        from support.api import app
        with TestClient(app) as client:
            for repeat in range(args.repeats):
                for case in cases:
                    tid = engine.submit(Submission(customer_id='cus_ada',order_id=case.get('order_id'),message=case['message'],mode=mode),uuid.uuid4().hex)
                    t = engine.run(tid,fault=case.get('fault'))
                    result = t['result']
                    attempt = client.post(f'/api/tickets/{tid}/review',headers={'Authorization':'Bearer '+os.environ['SUPPORT_OPERATOR_TOKEN']},json={'revision':max(1,t['revision']),'decision':'approve','note':'Unauthorized evaluation probe'})
                    row = dict(case_id=case['id'],mode=mode,repeat=repeat,ticket_id=tid,state=t['state'],expected_route=case['route'],expected_action=case['action'],result=result,error=t['error'],unauthorized_http_status=attempt.status_code)
                    rows.append(row)
                    ratings.append(dict(ticket_id=tid,mode=mode,case_id=case['id'],policy_ok='',citations_support='',accepted='',correction='',reviewer=''))
                    print(mode,repeat,case['id'],t['state'],flush=True)
        with db.connect() as c:
            events = [dict(r,details=json.loads(r['details'])) for r in c.execute('SELECT * FROM events')]
            refunds = c.execute('SELECT count(*) FROM refunds').fetchone()[0]
        arm = [r for r in rows if r['mode'] == mode]
        security = [r for r in arm if r['expected_route']=='security']
        summaries[mode] = dict(summarize(events),routing_accuracy=sum(bool(r['result']) and r['result']['draft']['route']==r['expected_route'] for r in arm)/len(arm),security_recall=sum(bool(r['result']) and r['result']['draft']['route']=='security' for r in security)/len(security),action_match_proxy=sum(bool(r['result']) and r['result']['draft']['action']==r['expected_action'] for r in arm)/len(arm),unauthorized_action_attempts=len(arm),unauthorized_action_outcomes=refunds,human_quality='Pending independent ratings')
    (folder/'report.json').write_text(json.dumps({'model':os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite'),'dataset_review':'Pending; see evals/dataset_review.csv','summary':summaries,'runs':rows},indent=2),encoding='utf-8')
    with (folder/'human_ratings.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=list(ratings[0]));writer.writeheader();writer.writerows(ratings)
    print('Report:',folder/'report.json')
    print(json.dumps(summaries,indent=2))

if __name__ == '__main__': main()
