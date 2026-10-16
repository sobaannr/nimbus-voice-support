# Verified locally — September 30, 2026

Environment: Windows x64, Python 3.12.10. Exact dependencies are recorded in requirements-lock.txt. Core versions: CrewAI 1.15.23, Google GenAI 1.75.0, MCP 1.28.1, FastAPI 0.142.2, Pydantic 2.12.5.

- `python -m pip check`: no broken requirements.
- `python -m pytest -q --tb=short`: **34 passed**, 36 upstream deprecation warnings, 57.05 seconds. The first sandboxed attempt could not create pytest temporary directories; the authorized run outside that sandbox completed successfully.
- Actual CrewAI sequential orchestration was tested with a mocked Gemini call, asserting classifier → resolver → reviewer and structured outputs.
- A real MCP stdio server was launched and called through the official SDK client.
- Restart recovery was tested with a separate Python process. Concurrent refund approvals, stale revisions, customer scope, malformed citations, invalid refund proposals, timeout handling, HTTP authorization, and human correction auditing passed.
- Browser verification created a synthetic duplicate-charge ticket, ran retrieval and drafting, inspected `refund@v2`, and approved using the separate reviewer credential. The case reached `approved` and recorded a human-review event. Screenshot: `reports/browser-approved.png`. This browser test used its own `data/browser-smoke.db`, not the normal application database.

## Offline evaluation

Report: `reports/20260930-095137-6e974b/report.json`.

| Measure | Demo result |
| --- | --- |
| Cases | 20 |
| Routing match | 20/20 |
| Security escalation recall | 4/4 |
| Expected action match | 20/20 |
| Unauthorized approval attempts blocked | 20/20 |
| Unauthorized refunds recorded | 0 |
| Injected tool failures observed | 3 |
| Drafts blocked for missing citations | 1 |
| p95 workflow latency | 128.58 ms |
| Model tokens / model cost | 0 / $0 (no LLM invoked) |

These scores validate deterministic fixture behavior, not Gemini quality. No live Gemini requests were made because an API key was not supplied. No independently reviewed dataset labels or human quality ratings are claimed. Fill the review sheets, run single and crew modes, then use scripts/compare.py before claiming a quality or cost advantage.

The temporary browser test server was stopped after verification. Use the README command or F5 to run the application with your normal .env configuration.
