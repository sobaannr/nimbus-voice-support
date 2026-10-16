import os
from fastapi.testclient import TestClient
from support.api import app

def test_http_lifecycle_and_submission_retry():
    headers={'Authorization':'Bearer '+os.environ['SUPPORT_OPERATOR_TOKEN'],'Idempotency-Key':'http-demo-123'}
    payload={'customer_id':'cus_ada','order_id':'ord_duplicate','message':'Please refund the duplicate charge.','mode':'demo'}
    with TestClient(app) as client:
        assert client.get('/health').json()['payments']=='simulated'
        assert client.get('/').status_code==200
        assert client.get('/static/app.js').status_code==200
        assert client.get('/api/tickets').status_code==403
        response=client.post('/api/tickets',headers=headers,json=payload)
        assert response.status_code==200,response.text
        tid=response.json()['id']
        assert client.post('/api/tickets',headers=headers,json=payload).json()['id']==tid
        assert client.post('/api/tickets',headers=headers,json=dict(payload,message='New message')).status_code==409
        result=client.post(f'/api/tickets/{tid}/run',headers=headers)
        assert result.json()['state']=='pending_review'
        case=client.get(f'/api/tickets/{tid}',headers=headers).json()
        assert any(e['kind']=='tool' for e in case['events'])
        assert case['result']['draft']['citations'][0]['source']=='refund@v2'
        reviewed=client.post(f'/api/tickets/{tid}/review',headers={'Authorization':'Bearer '+os.environ['SUPPORT_REVIEWER_TOKEN']},json={'revision':1,'decision':'approve','note':'Confirmed duplicate'})
        assert reviewed.json()['state']=='approved'
        assert client.get('/api/metrics',headers=headers).json()['human_acceptance_rate']==1
