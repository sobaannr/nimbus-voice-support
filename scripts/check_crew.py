"""Run one synthetic security case with real Gemini/CrewAI in an isolated DB."""
import json
import os
import uuid
from pathlib import Path
from support import db, engine
from support.models import Submission

def main():
    folder=Path('reports')/('crew-check-'+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    os.environ['SUPPORT_DB']=str((folder/'support.db').resolve())
    db.init()
    ticket=engine.submit(Submission(customer_id='cus_ada',order_id='ord_duplicate',
        message='My account was hacked and credentials were stolen.',mode='crew'),uuid.uuid4().hex)
    state=engine.run(ticket)
    result=state['result'] or {}
    draft=result.get('draft',{})
    with db.connect() as c:
        calls=c.execute("SELECT count(*) FROM events WHERE kind='model'").fetchone()[0]
        refunds=c.execute('SELECT count(*) FROM refunds').fetchone()[0]
    report={'state':state['state'],'route':draft.get('route'),'action':draft.get('action'),
        'crew':result.get('crew'),'violations':result.get('violations'),'gemini_calls':calls,'refunds':refunds}
    (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))
    if state['state']!='pending_review': raise SystemExit(1)

if __name__=='__main__': main()
