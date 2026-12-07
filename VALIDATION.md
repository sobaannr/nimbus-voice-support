# Verified locally — December 7, 2026

Environment: Windows x64, Python 3.12.10. Exact dependencies are recorded in requirements-lock.txt and requirements-voice-lock.txt.

- `python -m pytest -q` in `.venv` (core + CrewAI): **80 passed, 3 skipped** (voice SDK tests skip without the voice extra).
- `python -m pytest -q` in `.venv-voice` (core + voice + phone): **85 passed**.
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

These scores validate deterministic fixture behavior, not Gemini quality: the demo router and the seed labels were written together, so a perfect score is expected. **No live single/crew evaluation and no human ratings exist yet.** Earlier spot checks of live single mode on the eligible duplicate-charge case proposed the refund in only one of three runs; the action is now decided by code, and `model_action_match` in the evaluation report measures how often the model would have agreed. Review `evals/cases.json` and sign `evals/dataset_review.csv`, run `scripts/evaluate.py --modes single crew --repeats 3`, fill `human_ratings.csv`, then use `scripts/compare.py` before claiming a quality or cost advantage.
