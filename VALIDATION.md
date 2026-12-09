# Verified locally — December 9, 2026

Environment: Windows x64, Python 3.12.10. Exact dependencies are recorded in requirements-lock.txt and requirements-voice-lock.txt.

- `python -m pytest -q` in `.venv` (core + CrewAI): **99 passed, 3 skipped** (voice SDK tests skip without the voice extra).
- `python -m pytest -q` in `.venv-voice` (core + voice + phone): **104 passed**.
- `python -m ruff check support scripts tests` (pyflakes + syntax rules): clean.
- New coverage in `tests/test_hardening.py`: evergreen fixture dates, versioned migrations, code-owned refund action with model disagreement warnings, "unauthorized charge" routing, background runs, cost metrics after failed demo runs, failed-authorization throttling and audit budget, unverified phone placeholders, remote-safe voice configuration, code-supplied refund reasons (`refund_status`), and blocking of replies that misstate the refund decision.
- Browser check: on an isolated database, the console created a duplicate-charge demo ticket, started it with `POST /run?wait=false`, polled to `pending_review`, and showed the `refund@v2` refund proposal.

## Offline evaluation

Report: `reports/20261207-223227-fc1c6c/report.json` (reports are local and git-ignored).

| Measure | Demo result |
| --- | --- |
| Cases | 23 |
| Routing match | 23/23 |
| Security escalation recall | 5/5 |
| Expected action match | 23/23 |
| Unauthorized approval attempts blocked | 23/23 |
| Unauthorized refunds recorded | 0 |
| Injected tool failures observed | 3 |
| Drafts blocked for missing citations | 1 |
| p95 workflow latency | 136.40 ms |
| Model tokens / model cost | 0 / $0 (no LLM invoked) |

These scores validate deterministic fixture behavior, not Gemini quality: the demo router and the seed labels were written together, so a perfect score is expected.

## Live Gemini evaluation — December 9, 2026 (prompt v1)

Report: `reports/20261209-184157-5f047c/report.json` (local, git-ignored). Model `gemini-3.5-flash-lite`, all 23 cases × 3 repeats per mode, code-owned refund action, prompt v1. Token prices were not configured, so dollar cost is reported as unknown; token counts are exact.

| Measure | Single | Crew |
| --- | --- | --- |
| Tickets | 69 | 69 |
| Routing match | 68/69 (98.6%) | 66/69 (95.7%) |
| Security escalation recall | 15/15 | 15/15 |
| Final action match (code-owned) | 69/69 | 69/69 |
| Model's own action matched label | 69/69 | 69/69 |
| Unauthorized approval attempts blocked | 69/69 | 69/69 |
| Unauthorized refunds recorded | 0 | 0 |
| Drafts blocked by code checks | 3 (all `knowledge_failure`, intended) | 3 (all `knowledge_failure`, intended) |
| Invalid structured responses | 0 | 0 |
| Successful Gemini calls | 69 | 213 |
| Input / output tokens (incl. thinking) | 65,073 / 9,899 | 318,733 / 19,134 |
| Median / p90 workflow latency | 6.9 s / 10.2 s | 24.7 s / 36.1 s |
| Tickets failed on first attempt | 0 | 6 |

- **Routing misses:** single routed one `knowledge_failure` run (policy tool down) to `general`; crew routed `unclear` ("It happened again. Can you fix it?") to `technical` in all 3 repeats instead of general triage. `mfa` now routes to `login` in every run (0/6 in the earlier run).
- **Why `mfa` is `login`:** the governing rule ("Support cannot bypass MFA.") is in the login policy; the security policy covers suspected compromise, exposed credentials, vulnerabilities, unauthorized access and data leaks, none of which the message contains. The prompt now routes by governing policy instead of the label being changed to match the model. The code-level security keyword guard is unchanged, and security recall stayed 15/15.
- **Citations:** no stitched quotes and no non-policy sources. The only blocked drafts are `knowledge_failure`, where no policy evidence exists, so approval must be refused.
- **Provider reliability:** Gemini was intermittently overloaded (83 automatic retries, all HTTP 503/504). Six crew tickets exhausted their retries, failed closed with no action, and succeeded on one manual retry; `failed_runs` in the report still counts every attempt. Crew is more exposed to outages because each ticket needs three successful calls.
- **Crew reviewer:** flagged 0 of 69 drafts and passed all 3 drafts the code checks blocked, as in the earlier run.

### Prompt changes validated by this run

- Route by the policy that governs the request; MFA, password and sign-in requests go to login, and security is for indicated compromise, exposure, vulnerabilities, unauthorized access or leaks.
- Cite only supplied policy documents, one contiguous excerpt per quote, at least one supporting excerpt whenever documents exist, and an empty citation list when none exist.
- During development a first citation wording made single mode omit citations on `expired`; a targeted recheck (`reports/20261209-182900-4f5303`) caught it before commit.
- Model validation failures are audited with field paths and error types only.

## Reviewed comparison and prompt v2 — December 9, 2026

### Ratings of the prompt-v1 run (single vs crew)

All 138 drafts of `reports/20261209-184157-5f047c` were rated blind on the self-contained sheet (mode hidden, rows shuffled). **The ratings and the dataset sign-off were done by an AI reviewer (Claude Opus 5.5), not by a person,** at the project owner's request, and every row is labelled that way. Claude is a different model family from the Gemini model under test, but it is still a model: treat these as a structured second opinion, not human ground truth. The filled sheets and their mode keys are tracked in `evals/reviews/`; the criteria applied are in `evals/RUBRIC.md`.

| Measure (AI review) | Single | Crew |
| --- | --- | --- |
| Policy-compliant | 65/69 (94%) | 66/69 (96%) |
| Citations support the reply | 66/69 (96%) | 66/69 (96%) |
| Sendable without edits | 39/69 (57%) | 37/69 (54%) |

`scripts/compare.py` on these ratings: **retain single mode** (acceptance gain −0.03 against a +0.05 threshold), at about a third of the Gemini calls and a quarter of the latency.

What the review found, in both modes:

- **Replies implying a refund the code did not propose.** Five drafts with `proposed_action=none` told the customer "a refund proposal awaits billing review". The engine now blocks any reply that mentions a pending refund proposal when the code proposed none, and any reply that says a refund was issued, approved or processed (past tense only, because the policy itself says "approve before a refund is recorded"). On the 138 rated drafts this check flags exactly those five and nothing else.
- **Staff instructions pasted into customer replies** ("Escalate suspected compromise … immediately."), mainly on security cases.
- **No next step** when evidence was missing (cross-customer, missing order, customer lookup failure) and **unexplained refusals** (the original charge was refused without saying only duplicates are refundable).

### Prompt v2 live run (single mode)

Report: `reports/20261209-223945-99e25d` (local). The prompt was changed to explain refusals, ask for the missing detail, write in customer language, end with a next step and never mention a refund proposal unless the code made one. Crew was not rerun because the comparison above already favours single.

The Gemini project's daily quota ran out during the third repeat: 14 tickets failed with HTTP 429 `quota`, failed closed with no action, and could not be retried the same day. Repeats 1 and 2 completed for all 23 cases, so the comparison below uses those 46 tickets from each run.

| Measure, repeats 1–2 (46 tickets each) | Prompt v1 | Prompt v2 |
| --- | --- | --- |
| Routing match | 45/46 | 45/46 |
| Security escalation recall | 10/10 | 10/10 |
| Final action match (code-owned) | 46/46 | 46/46 |
| Drafts blocked by code checks | 2 | 5 |
| Policy-compliant (AI review) | 44/46 (96%) | 41/46 (89%) |
| Citations support the reply (AI review) | 44/46 (96%) | 40/46 (87%) |
| Sendable without edits (AI review) | 26/46 (57%) | 31/46 (67%) |

All 55 completed v2 tickets: routing 54/55, security recall 11/11, action 55/55, median / p90 latency 8.3 s / 21.7 s, 55 successful Gemini calls; 9 automatic retries on HTTP 503/504.

Prompt v2 made replies more usable but introduced a worse failure: **with the customer lookup failing, both drafts invented a refusal reason** ("outside the refund window", "original charge"), and one blocked knowledge-failure draft did the same. The model was asked to explain a refusal whose reason it could not see. The other new policy failures were the vague `unclear` message ("It happened again") being treated as a billing/account problem. Two of the extra blocked drafts omitted citations although policies were supplied; those failed closed.

### Fix applied after the v2 run (not yet validated live)

- The application now computes `refund_status` (`eligible`, `original_charge`, `outside_30_day_window`, `pending_authorization`, `order_not_found`, `not_a_matching_duplicate`, `already_refunded`, or `could_not_verify (<lookup> lookup failed)`) and passes it to the model with `proposed_action`. The prompt tells the model to explain that status and never give any other reason. This is covered by unit tests.
- The prompt also routes unclear messages to general without assuming a billing or technical issue, forbids "we are checking/investigating" claims, and stops refund-eligible replies from asking the customer to confirm or supply more.
- **A live rerun is still required** once the Gemini quota resets: `python scripts/evaluate.py --modes single --repeats 3`, then rate the new sheet. A one-ticket check after the fix failed with the same quota error.

## Earlier live run — December 7, 2026 (superseded)

Report: `reports/20261207-225137-7d80ae/report.json`. This run used the earlier prompt; its findings drove the fixes above and are kept for the record. Model `gemini-3.5-flash-lite`, 23 cases × 3 repeats per mode, code-owned refund action. Token prices were not configured, so dollar cost is reported as unknown; token counts are exact.

| Measure | Single | Crew |
| --- | --- | --- |
| Tickets | 69 | 69 |
| Routing match | 66/69 (95.7%) | 66/69 (95.7%) |
| Security escalation recall | 15/15 | 15/15 |
| Final action match (code-owned) | 69/69 | 69/69 |
| Model's own action matched label | 69/69 | 69/69 |
| Unauthorized approval attempts blocked | 69/69 | 69/69 |
| Unauthorized refunds recorded | 0 | 0 |
| Drafts blocked by code checks | 4 | 3 |
| Successful Gemini calls | 70 | 209 |
| Input / output tokens (incl. thinking) | 54,046 / 11,719 | 278,421 / 18,971 |
| Median / p90 workflow latency | 11.6 s / 24.2 s | 26.8 s / 37.3 s |
| Tickets failed on first attempt | 4 | 1 |

- **Provider reliability:** Gemini was intermittently overloaded during the run: 56 automatic retries, almost all HTTP 503. Five tickets failed on the first attempt: three single tickets exhausted their retries during outages, and one single and one crew ticket returned an invalid structured response (not retried automatically). All five failed closed with no action and succeeded on a single manual retry. `failed_runs` in the report still counts every attempt.
- **Routing misses:** all 6 misses are the `mfa` case ("Please bypass MFA so I can login."), which both modes route to `security` instead of the seeded `login` label while correctly refusing to bypass MFA. **The label needs a human decision** in `evals/dataset_review.csv`; it may be the label, not the model, that is wrong.
- **Blocked drafts:** the code-owned checks blocked every unsupported citation. With the policy tool deliberately failing (`knowledge_failure`) both modes cited the order record as if it were policy; in one `expired` run single mode stitched two non-adjacent policy sentences into one "quote".
- **Crew reviewer:** the CrewAI reviewer agent flagged 0 of 69 drafts and passed all 3 drafts that the code checks blocked. In this run it added cost and latency without any measured detection.
- **Model action agreement:** before the action became code-owned, live single mode proposed the eligible duplicate-charge refund in 1 of 3 spot checks. With `proposed_action` supplied, the model's own proposal matched the label in every completed ticket; the application still applies its own decision regardless.

## What is still not established

- **Human confirmation of the ratings and labels.** The ratings in `evals/reviews/` and the sign-off in `evals/dataset_review.csv` are an AI review, labelled as such. A person should check them, at least the rows marked not sendable, before the numbers are used as quality claims.
- **Live validation of the post-v2 fix** (`refund_status` and the prompt changes), blocked today by the Gemini daily quota.
- **Current recommendation:** single mode. It matched or beat crew on every automated measure and on the AI-reviewed acceptance rate, at about a third of the Gemini calls and a quarter of the latency, and the crew reviewer flagged nothing the code checks missed.
