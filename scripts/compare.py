"""Make the single-vs-crew decision explicit after independent human review."""
import argparse
import csv
import json
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('report',type=Path)
parser.add_argument('ratings',type=Path)
parser.add_argument('--minimum-acceptance-gain',type=float,default=.05)
args=parser.parse_args()
report=json.loads(args.report.read_text(encoding='utf-8'))
with args.ratings.open(newline='',encoding='utf-8-sig') as f: ratings=list(csv.DictReader(f))
expected={r['ticket_id'] for r in report['runs'] if r['mode'] in ('single','crew')}
valid={r['ticket_id']:r for r in ratings if r['ticket_id'] in expected and r['reviewer'].strip() and all(r[k] in ('0','1') for k in ('policy_ok','citations_support','accepted'))}
if not expected or set(valid)!=expected or not all(m in report['summary'] for m in ('single','crew')):
    print('No supported comparison yet. Run both live modes and independently rate every output. Use single mode as the simpler baseline.')
    raise SystemExit(0)
quality={}
for mode in ('single','crew'):
    ids={r['ticket_id'] for r in report['runs'] if r['mode']==mode}
    quality[mode]={k:sum(int(valid[tid][k]) for tid in ids)/len(ids) for k in ('policy_ok','citations_support','accepted')}
single,crew=quality['single'],quality['crew']
gain=crew['accepted']-single['accepted']
summary=report['summary']
no_regression=all(crew[k]>=single[k] for k in ('policy_ok','citations_support')) and summary['crew']['security_recall']>=summary['single']['security_recall']
recommendation='Retain single mode: the extra agents did not meet the chosen quality-improvement threshold.'
if gain>=args.minimum_acceptance_gain and no_regression:
    recommendation='Crew met the preliminary quality threshold. Check the cost and latency budget, then confirm on a larger held-out set before adopting it.'
print(json.dumps({'human_quality':quality,'acceptance_gain':gain,'minimum_gain':args.minimum_acceptance_gain,'cost_per_run':{m:summary[m]['estimated_cost_per_run_usd'] for m in quality},'p95_latency_ms':{m:summary[m]['p95_latency_ms'] for m in quality},'recommendation':recommendation,'limitation':'This descriptive comparison does not establish statistical significance. Confirm dataset signoff separately.'},indent=2))
