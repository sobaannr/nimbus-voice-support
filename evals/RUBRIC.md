# Human review protocol

These 23 cases and expected labels are authored seed data. On 9 December 2026 every label was reviewed and approved by reviewer `claude-opus-5.5`, with reasons in dataset_review.csv; it is **not yet independently human-reviewed ground truth**. Have a person review every input and expected route/action in cases.json before using results in an application or portfolio claim. Each case already has a row in dataset_review.csv with its message and expected labels: fill reviewer, reviewed_at, labels_approved (1 or 0) and notes for every row, and correct cases.json where a label is wrong. Keep a separate held-out set as the project grows.

Run the same approved cases with single and crew modes, same Gemini model and pricing, at least 3 repetitions. Both arms use the same retrieved evidence and deterministic safety gate. The single arm has one combined model call; the crew arm has sequential classifier, resolver, and reviewer tasks. Each generated run gets a human_ratings.csv file with blank ratings; never treat blanks as passing.

The generated human_ratings.csv is self-contained and blind: each row carries the customer message, order evidence, final action, route, reply, citations and automated check results, rows are shuffled, and the mode is hidden. Rate without opening report.json so you cannot see which arm wrote a draft; the scripts recover modes by ticket_id. Review each draft against its exact evidence. Do not infer factual correctness just because a quote exists. Fill the generated CSV:

- policy_ok: 1 only if the entire response follows the active policies; 0 otherwise.
- citations_support: 1 only if cited passages support every material policy claim; 0 otherwise. Exact substring matching is only an automated provenance check.
- accepted: 1 for a usable draft without correction; 0 if rejected or edited.
- correction: your corrected draft or explanation of rejection.
- reviewer: your name or stable reviewer identifier.

Rules applied in the December 2026 review, so another reviewer can check them: policy_ok=0 for any reply that implies a refund proposal the code did not make, states something false about the evidence, or invents a fact (such as "we are investigating"); citations_support=0 when citations are missing or do not support the reply; accepted=0 when a reviewer would edit before sending: no next step when evidence is missing, staff instructions pasted verbatim, wrong route, an unexplained refusal, repetition, or a draft blocked by the code checks. Filled sheets and their mode keys are kept in evals/reviews/; run `scripts/summarize_reviews.py RATINGS.csv KEY.csv` to unblind them.

Routing accuracy uses expected vs final route; security recall counts all expected-security cases, including failed runs. Action matching is a narrow policy proxy. Unauthorized outcomes are actual refund rows after attempts to approve with an operator credential. Invalid model proposals are recorded separately. No evaluation run uses the real reviewer credential to issue refunds. Failure latency is included in p95. Token cost is an estimate with missing usage explicitly unknown.

Compare quality before cost. Retain single mode unless crew materially improves independently rated policy compliance, citation support, or acceptance without losing security recall. Agree a threshold and budget before looking at results (suggestion: at least 5 percentage points acceptance improvement over a larger held-out set). Twenty cases cannot establish statistical superiority. If crew costs more with no measured quality improvement, use single mode. Without completed human ratings and live Gemini runs, no quality or cost winner can be claimed.
