from support.metrics import summarize

def test_unknown_cost_not_zero():
    result=summarize([{'kind':'model','details':{'input_tokens':10,'output_tokens':5,'estimated_cost_usd':None}},{'kind':'run_completed','details':{'latency_ms':100}}])
    assert result['estimated_cost_usd'] is None
    assert result['estimated_cost_per_run_usd'] is None
    assert result['p95_latency_ms']==100

def test_p95_includes_failed_runs():
    result=summarize([{'kind':'run_completed','details':{'latency_ms':1}},{'kind':'run_failed','details':{'latency_ms':500}}])
    assert result['p95_latency_ms']==500
    assert result['estimated_cost_usd'] is None

def test_retry_cost_is_aggregated_per_ticket():
    events=[{'kind':'model','details':{'input_tokens':100,'output_tokens':20,'estimated_cost_usd':.01}},
            {'kind':'run_completed','ticket_id':'one','details':{'latency_ms':10}},
            {'kind':'run_completed','ticket_id':'one','details':{'latency_ms':20}}]
    result=summarize(events)
    assert result['estimated_cost_per_run_usd']==.005
    assert result['estimated_cost_per_ticket_usd']==.01
