# Verified locally — December 9, 2026

Environment: Windows x64, Python 3.12.10. Exact dependencies are recorded in requirements-lock.txt and requirements-voice-lock.txt.

- `python -m pytest -q` in `.venv` (core + CrewAI): **81 passed, 3 skipped** (voice SDK tests skip without the voice extra).
- `python -m pytest -q` in `.venv-voice` (core + voice + phone): **86 passed**.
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

## Live Gemini evaluation — December 7, 2026

Report: `reports/20261207-225137-7d80ae/report.json` (local, git-ignored). Model `gemini-3.5-flash-lite`, 23 cases × 3 repeats per mode, code-owned refund action. Token prices were not configured, so dollar cost is reported as unknown; token counts are exact.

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

### Prompt fix and targeted recheck — December 9, 2026

The citation rules now say: only supplied policy documents are citation sources, each quote is one contiguous excerpt, and at least one excerpt must support the reply whenever documents exist. Model validation failures now record field paths and error types (never content).

A first wording made single mode omit citations on `expired` (3/3 blocked); it was corrected before this commit. Recheck of the final prompt (`reports/20261209-182900-4f5303`, cases `expired`, `knowledge_failure`, `duplicate`, `original`, 3 repeats per mode):

| Case | Single | Crew |
| --- | --- | --- |
| duplicate | 3/3 clean, cited | 3/3 clean, cited |
| original | 3/3 clean, cited | 3/3 clean, cited |
| expired | 3/3 clean, cited | 3/3 clean, cited (one provider outage, retried) |
| knowledge_failure | 3/3 blocked: no citation | 3/3 blocked: no citation |

`knowledge_failure` remaining blocked is intended: without policy evidence a draft cannot be approved, and it now fails for the honest reason instead of a misattributed citation.

## What is still not established

- **Human quality ratings.** `human_ratings.csv` for the live run is unrated, so `scripts/compare.py` correctly declines to choose between modes. Automated metrics are identical; crew costs about 3× the calls, 5× the input tokens and 2.3× the median latency, and its reviewer caught nothing. Unless human ratings show a quality gain, single mode is the recommended configuration.
- **Dataset sign-off,** including the `mfa` label decision.
- **Full rerun with the final prompt.** Only the four affected and guard cases were rechecked live.
