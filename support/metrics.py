import math

METRIC_KINDS = ("run_completed","run_failed","model","model_failure","human_review","tool","authorization_denied")

def _usage_unknown(event):
    """True when an event means provider usage may be unreported."""
    if event["kind"] == "model_failure": return True
    if event["kind"] == "model": return event["details"].get("estimated_cost_usd") is None
    # Older run_failed events lack model_invoked; treat them conservatively as unknown.
    if event["kind"] == "run_failed": return event["details"].get("model_invoked", True)
    return False

def summarize(events):
    terminal_events = [e for e in events if e["kind"] in ("run_completed","run_failed")]
    ticket_ids = {e.get("ticket_id") for e in terminal_events if e.get("ticket_id")}
    terminal = [e["details"] for e in terminal_events]
    latencies = sorted(e["latency_ms"] for e in terminal)
    models = [e["details"] for e in events if e["kind"] == "model"]
    human = [e["details"] for e in events if e["kind"] == "human_review"]
    completed = [e["details"] for e in events if e["kind"] == "run_completed" and "model_action_agrees" in e["details"]]
    unknown_events = [e for e in events if _usage_unknown(e)]
    unknown = bool(unknown_events)
    unknown_runs = {e.get("run_id") or id(e) for e in unknown_events}
    cost = sum(e["estimated_cost_usd"] or 0 for e in models)
    return {
        "runs":len(terminal),"failed_runs":sum(e["kind"] == "run_failed" for e in events),
        "p95_latency_ms":latencies[max(0,math.ceil(.95*len(latencies))-1)] if latencies else None,
        "input_tokens":sum(e["input_tokens"] for e in models),"output_tokens_including_thinking":sum(e["output_tokens"] for e in models),
        "estimated_cost_usd":None if unknown else cost,
        "estimated_cost_per_run_usd":None if unknown or not terminal else cost/len(terminal),
        "estimated_cost_per_ticket_usd":None if unknown or not ticket_ids else cost/len(ticket_ids),
        "known_cost_usd":cost if models else 0,
        "runs_with_unknown_cost":len(unknown_runs),
        "tickets_processed":len(ticket_ids),
        "cost_note":"Totals are null when any model run may have unreported usage; known_cost_usd sums only reported usage. Demo uses no tokens.",
        "tool_failures":sum(e["kind"] == "tool" and not e["details"]["ok"] for e in events),
        # Denials over the audit-write budget are folded into the next logged row's suppressed_before.
        "authorization_denials":sum(1+e["details"].get("suppressed_before",0) for e in events if e["kind"] == "authorization_denied"),
        "invalid_proposals":sum(e["details"].get("proposal_violations",0)>0 for e in events),
        "model_action_agreement":sum(e["model_action_agrees"] for e in completed)/len(completed) if completed else None,
        "human_reviews":len(human),"reviewer_overrides":sum(e["override"] for e in human),
        "human_acceptance_rate":sum(e["decision"] == "approve" and not e["override"] for e in human)/len(human) if human else None,
    }
