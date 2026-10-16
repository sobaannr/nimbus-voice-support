"""Export local voice telemetry; this report still requires human review."""
import argparse
import json
from pathlib import Path
from support import db
from support.voice import store
from support.voice.metrics import summary

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session_id')
    args=parser.parse_args()
    db.init()
    store.init()
    result=store.public(args.session_id)
    with db.connect() as c:
        result['turns']=[dict(r) for r in c.execute('SELECT * FROM voice_turns WHERE session_id=? ORDER BY seq',(args.session_id,))]
        result['events']=[dict(r,details=json.loads(r['details'])) for r in c.execute('SELECT * FROM voice_events WHERE session_id=? ORDER BY id',(args.session_id,))]
    result['metrics']=summary(result['events'])
    result['evaluation_status']='Telemetry only; human policy/audio review required'
    destination=Path('reports')/('voice-'+result['id']+'.json')
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(destination.resolve())

if __name__=='__main__': main()
