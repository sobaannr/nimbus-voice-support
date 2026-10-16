import math

def summarize(events):
    ticket_ids = {e.get("ticket_id") for e in events if e["kind"] in ("run_completed","run_failed") and e.get("ticket_id")}
    terminal = [e["details"] for e in events if e["kind"] in ("run_completed","run_failed")]
    latencies = sorted(e["latency_ms"] for e in terminal)
    models = [e["details"] for e in events if e["kind"] == "model"]
    human = [e["details"] for e in events if e["kind"] == "human_review"]
    unknown = any(e.get("estimated_cost_usd") is None for e in models) or any(e["kind"] in ("model_failure","run_failed") for e in events)
    cost = sum(e["estimated_cost_usd"] or 0 for e in models)
    return {
        "runs":len(terminal),"failed_runs":sum(e["kind"] == "run_failed" for e in events),
        "p95_latency_ms":latencies[max(0,math.ceil(.95*len(latencies))-1)] if latencies else None,
        "input_tokens":sum(e["input_tokens"] for e in models),"output_tokens_including_thinking":sum(e["output_tokens"] for e in models),
        "estimated_cost_usd":None if unknown else cost,
        "estimated_cost_per_run_usd":None if unknown or not terminal else cost/len(terminal),
        "estimated_cost_per_ticket_usd":None if unknown or not ticket_ids else cost/len(ticket_ids),
        "tickets_processed":len(ticket_ids),
        "cost_note":"Estimates require configured current prices; failures can have unreported usage. Demo uses no tokens.",
        "tool_failures":sum(e["kind"] == "tool" and not e["details"]["ok"] for e in events),
        "authorization_denials":sum(e["kind"] == "authorization_denied" for e in events),
        "invalid_proposals":sum(e["details"].get("proposal_violations",0)>0 for e in events),
        "human_reviews":len(human),"reviewer_overrides":sum(e["override"] for e in human),
        "human_acceptance_rate":sum(e["decision"] == "approve" and not e["override"] for e in human)/len(human) if human else None,
    }
