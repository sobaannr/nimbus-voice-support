"""Summarize human ratings per mode. Usage: summarize_reviews.py RATINGS.csv [REPORT.json | KEY.csv]

Rating sheets are blind (no mode column); modes come from the report.json next to the
ratings file unless another report, or a key CSV with ticket_id and mode columns (as kept in
evals/reviews/), is given. Older sheets with a mode column also work.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ratings_path = Path(sys.argv[1])
report_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ratings_path.with_name('report.json')
with ratings_path.open(newline='',encoding='utf-8-sig') as f:
    rows = list(csv.DictReader(f))
modes = {}
if report_path.suffix == '.csv':
    with report_path.open(newline='',encoding='utf-8-sig') as f:
        modes = {r['ticket_id']:r['mode'] for r in csv.DictReader(f)}
elif report_path.exists():
    modes = {r['ticket_id']:r['mode'] for r in json.loads(report_path.read_text(encoding='utf-8'))['runs']}
groups = defaultdict(list)
for row in rows:
    mode = row.get('mode') or modes.get(row['ticket_id'])
    if not mode: raise SystemExit(f"No mode for ticket {row['ticket_id']}; pass the matching report.json")
    groups[mode].append(row)
out = {}
for mode, items in groups.items():
    rated = [r for r in items if r['reviewer'].strip() and all(r[k] in ('0','1') for k in ('policy_ok','citations_support','accepted'))]
    out[mode] = {'total':len(items),'reviewed':len(rated),
                 **{k:sum(int(r[k]) for r in rated)/len(rated) if rated else None for k in ('policy_ok','citations_support','accepted')}}
print(json.dumps(out,indent=2))
