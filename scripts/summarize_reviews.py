import csv
import json
import sys
from collections import defaultdict

groups=defaultdict(list)
with open(sys.argv[1],newline='',encoding='utf-8') as f:
    for row in csv.DictReader(f): groups[row['mode']].append(row)
out={}
for mode,rows in groups.items():
    rated=[r for r in rows if r['reviewer'].strip() and all(r[k] in ('0','1') for k in ('policy_ok','citations_support','accepted'))]
    out[mode]={'total':len(rows),'reviewed':len(rated),**{k:sum(int(r[k]) for r in rated)/len(rated) if rated else None for k in ('policy_ok','citations_support','accepted')}}
print(json.dumps(out,indent=2))
