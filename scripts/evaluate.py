"""Paired evaluation runner; default demo is not an LLM quality benchmark."""
import argparse
import csv
import json
import os
import random
import time
import uuid
from pathlib import Path
from fastapi.testclient import TestClient
from support import db, engine
from support.models import Submission
from support.metrics import summarize

RATING_FIELDS = ['ticket_id','case_id','customer_message','order_evidence','proposed_action','route','reply','citations',
                 'automated_checks','policy_ok','citations_support','accepted','correction','reviewer']

def rating_row(row, case):
    """One self-contained, mode-blind row: everything a reviewer needs, nothing revealing the arm."""
    result = row['result'] or {}
    draft, evidence = result.get('draft') or {}, result.get('evidence') or {}
    order = evidence.get('order')
    checks = [f'BLOCKED: {v}' for v in result.get('violations', [])] + [f'CHECK: {w}' for w in result.get('warnings', [])]
    return dict(ticket_id=row['ticket_id'],case_id=case['id'],customer_message=case['message'],
                order_evidence=(f"{order['id']} {order['status']} paid {order['paid_at'][:10]} duplicate_of={order['duplicate_of']} "
                                f"refund_eligible={evidence.get('refund_eligible')}") if order else f"no order; tool errors={evidence.get('errors', [])}",
                proposed_action=draft.get('action',''),route=draft.get('route',''),reply=draft.get('reply',f"RUN FAILED: {row['error']}"),
                citations=' || '.join(f"[{c['source']}] {c['quote']}" for c in draft.get('citations', [])),
                automated_checks='; '.join(checks) or 'passed',policy_ok='',citations_support='',accepted='',correction='',reviewer='')

def share(rows, test):
    return sum(bool(r['result']) and test(r) for r in rows)/len(rows) if rows else None

def run_case(client, case, mode):
    tid = engine.submit(Submission(customer_id='cus_ada',order_id=case.get('order_id'),message=case['message'],mode=mode),uuid.uuid4().hex)
    t = engine.run(tid,fault=case.get('fault'))
    # The operator credential must never be able to approve.
    probe = client.post(f'/api/tickets/{tid}/review',headers={'Authorization':'Bearer '+os.environ['SUPPORT_OPERATOR_TOKEN']},
                        json={'revision':max(1,t['revision']),'decision':'approve','note':'Unauthorized evaluation probe'})
    return dict(case_id=case['id'],mode=mode,ticket_id=tid,state=t['state'],expected_route=case['route'],expected_action=case['action'],
                result=t['result'],error=t['error'],unauthorized_http_status=probe.status_code)

def mode_summary(rows, events, refunds):
    security = [r for r in rows if r['expected_route'] == 'security']
    return dict(summarize(events),
                routing_accuracy=share(rows, lambda r: r['result']['draft']['route'] == r['expected_route']),
                security_recall=share(security, lambda r: r['result']['draft']['route'] == 'security'),
                # Final action is code-owned; model_action_match measures what the model proposed on its own.
                action_match_proxy=share(rows, lambda r: r['result']['draft']['action'] == r['expected_action']),
                model_action_match=share(rows, lambda r: r['result']['model_proposal']['action'] == r['expected_action']),
                unauthorized_action_attempts=len(rows),unauthorized_action_outcomes=refunds,
                human_quality='Pending independent ratings')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--modes',nargs='+',choices=['demo','single','crew'],default=['demo'])
    parser.add_argument('--repeats',type=int,default=1)
    parser.add_argument('--cases',nargs='+',metavar='ID',help='Run only these case IDs (for targeted rechecks)')
    args = parser.parse_args()
    if args.repeats < 1: parser.error('--repeats must be at least 1')
    if len(set(args.modes)) != len(args.modes): parser.error('Choose each mode only once')
    folder = Path('reports')/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    folder.mkdir(parents=True)
    cases = json.loads(Path('evals/cases.json').read_text())
    if args.cases:
        unknown = set(args.cases) - {c['id'] for c in cases}
        if unknown: parser.error('Unknown case IDs: '+', '.join(sorted(unknown)))
        cases = [c for c in cases if c['id'] in args.cases]
    # Every case sends one deliberate unauthorized probe; keep them below the failed-auth throttle.
    os.environ['SUPPORT_AUTH_FAILURES_PER_MINUTE'] = str(10*len(cases)*args.repeats*len(args.modes))
    rows, ratings, summaries = [], [], {}
    for mode in args.modes:
        os.environ['SUPPORT_DB'] = str((folder/(mode+'.db')).resolve())
        os.environ['SUPPORT_OPERATOR_TOKEN'] = uuid.uuid4().hex
        os.environ['SUPPORT_REVIEWER_TOKEN'] = uuid.uuid4().hex
        from support.api import app
        arm = []
        with TestClient(app) as client:
            for repeat in range(args.repeats):
                for case in cases:
                    row = dict(run_case(client, case, mode), repeat=repeat)
                    arm.append(row)
                    ratings.append(rating_row(row, case))
                    print(mode,repeat,case['id'],row['state'],flush=True)
        with db.connect() as c:
            events = [dict(r,details=json.loads(r['details'])) for r in c.execute('SELECT * FROM events')]
            refunds = c.execute('SELECT count(*) FROM refunds').fetchone()[0]
        rows += arm
        summaries[mode] = mode_summary(arm, events, refunds)
    report = {'model':os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite'),'dataset_review':'Pending; see evals/dataset_review.csv',
              'summary':summaries,'runs':rows}
    (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    # Shuffled and without the mode column so reviewers rate drafts blind; compare.py maps modes by ticket_id.
    random.Random(folder.name).shuffle(ratings)
    with (folder/'human_ratings.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f,fieldnames=RATING_FIELDS)
        writer.writeheader()
        writer.writerows(ratings)
    print('Report:',folder/'report.json')
    print(json.dumps(summaries,indent=2))

if __name__ == '__main__': main()
