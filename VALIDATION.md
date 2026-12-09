# Verified locally — December 9, 2026

Environment: Windows x64, Python 3.12.10. Exact dependencies are recorded in requirements-lock.txt and requirements-voice-lock.txt.

- `python -m pytest -q` in `.venv` (core + CrewAI): **84 passed, 3 skipped** (voice SDK tests skip without the voice extra).
- `python -m pytest -q` in `.venv-voice` (core + voice + phone): **89 passed**.
- `python -m ruff check support scripts tests` (pyflakes + syntax rules): clean.
- New coverage in `tests/test_hardening.py`: evergreen fixture dates, versioned migrations, code-owned refund action with model disagreement warnings, "unauthorized charge" routing, background runs, cost metrics after failed demo runs, failed-authorization throttling and audit budget, unverified phone placeholders, and remote-safe voice configuration.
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

## Live Gemini evaluation — December 9, 2026 (current prompt)

Report: `reports/20261209-184157-5f047c/report.json` (local, git-ignored). Model `gemini-3.5-flash-lite`, all 23 cases × 3 repeats per mode, code-owned refund action, final prompt. Token prices were not configured, so dollar cost is reported as unknown; token counts are exact.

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

- **Human quality ratings.** The live run's `human_ratings.csv` is blind and self-contained (message, evidence, reply, citations and automated checks per row; shuffled; mode hidden) but unrated, so `scripts/compare.py` correctly declines to choose between modes. Ratings must come from a person, not from the system being evaluated.
- **Dataset sign-off.** `evals/dataset_review.csv` lists every case with its expected labels, awaiting a reviewer.
- **Current recommendation on automated evidence:** single mode. It matched or beat crew on every automated measure while using about a third of the Gemini calls, a fifth of the input tokens and roughly a quarter of the median latency, and the crew reviewer added no detection. Keep CrewAI only if human ratings show a quality gain worth that cost.
