# Nimbus — Customer Support Resolution System

**Now includes real-time voice:** LiveKit + Gemini Live, browser audio, interruptions, scoped tools, persistent conversations, confirmed escalation and optional Twilio SIP. Start with **[VOICE.md](VOICE.md)** for VS Code setup, the exact workflow, deployment and evaluation limits.

A complete local support application for a fictional SaaS company. Gemini is the **only LLM provider**. FastAPI serves a review console, SQLite persists tickets and decisions, and a real MCP server exposes ticket-scoped reads. The application records simulated refunds; it never charges a card or sends a customer email.

## Start in VS Code on Windows

1. Install Python **3.12** and VS Code's Python extension. Open this project folder in VS Code (`File → Open Folder`).
2. Open `Terminal → New Terminal` (PowerShell). Run from the project root:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev,crew]"
   .\.venv\Scripts\python.exe scripts\setup_env.py
   ```

   The full CrewAI dependency set is large. For only demo and single-model modes, install `".[dev]"`. These commands call the virtual-environment interpreter directly, so PowerShell activation-policy changes are unnecessary.

   `requirements-lock.txt` records the exact dependency versions verified on Windows x64 / Python 3.12. To reproduce that environment on another Windows machine, run `python -m pip install -r requirements-lock.txt` inside your virtual environment, followed by `python -m pip install -e . --no-deps`.

3. Open `.env`. The setup script generates two different local credentials, `SUPPORT_OPERATOR_TOKEN` and `SUPPORT_REVIEWER_TOKEN`. Keep them private. Add your Gemini key to `GEMINI_API_KEY` for live model modes. Set `GEMINI_MODEL` to a model enabled for your account; the example is `gemini-3.5-flash-lite`. Demo mode needs no API key. Get a key from [Google AI Studio](https://aistudio.google.com/apikey).
4. Use `Ctrl+Shift+P → Python: Select Interpreter` and choose `.venv\Scripts\python.exe`.
5. Start the server:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn support.api:app --host 127.0.0.1 --port 8000
   ```

   Alternatively press F5 and choose **Nimbus API**. Visit [the console](http://127.0.0.1:8000). API documentation is at [OpenAPI docs](http://127.0.0.1:8000/docs). The console is an internal operator interface, not an unauthenticated customer portal.
6. Copy the operator token from `.env` into the console. Click **Connect / refresh**. Enter the reviewer token only when reviewing. Tokens remain in page memory, not browser storage.

Stop with Ctrl+C. Start with the same command to resume using the same database. Do not delete `data/support.db` when testing persistence.

## Exact duplicate-charge workflow

1. Choose **Ada Chen**, order `ord_duplicate`, and the prefilled duplicate-charge message.
2. Choose a workflow and click **Create ticket**. Submission saves the ticket before any model call. Identical retries with the same idempotency key return the same ticket; reusing that key with different content returns HTTP 409.
3. Click **Run / resume workflow**. A persisted lease prevents competing runs. The console starts the run in the background (`POST /run?wait=false`) and polls the case; API clients may still use the default blocking call.
4. The orchestrator invokes scoped customer, order, and policy tools. The order tool matches both the order ID and the ticket's customer. Retrieval searches current versioned policy text; old versions remain in the knowledge file but are excluded from current results.
5. The order is a settled $29 USD duplicate of the same customer's original invoice charge. Code checks amount, currency, invoice, ownership, payment age, duplicate linkage, and existing refunds. The active refund policy is `refund@v2`. From these records plus the customer's duplicate-charge request, **code decides `proposed_action`** (`refund` or `none`) and `refund_status` (the reason, such as `original_charge` or `outside_30_day_window`) before any model runs. The model explains that status and is never asked to work out the reason itself.
6. **Demo:** deterministic fixture produces a draft, without any LLM. **Single:** one Gemini call classifies and drafts a structured resolution, writing the reply for the code-decided action. **Crew:** Gemini powers a sequential CrewAI classifier, resolver, and reviewer, each with validated structured output. All arms receive the same evidence bundle.
7. Code validates the schema, citation IDs and exact excerpts, security escalation, and the reply's refund wording (a reply saying a refund was issued, or mentioning a refund proposal the code did not make, is blocked), then applies its own action. A model that proposes a refund the evidence does not support produces a blocking violation; a model that misses an eligible refund produces a non-blocking reviewer warning, and its original proposal is kept in `model_proposal` for evaluation. Crew's reviewer can flag a draft but cannot approve a refund. A flagged draft cannot be approved through the API.
8. The ticket enters **pending_review**, routed to **billing**. Inspect the draft, retrieved order, policy citations, and audit events. No refund exists yet. You can stop and restart the process here without losing the case.
9. An authorized reviewer supplies the separate reviewer credential, adds a decision note, and approves or rejects the current revision. An optional edited response is retained as a reviewer override. No customer message is sent.
10. Approval rechecks the order in an immediate SQLite transaction and records exactly one **simulated** refund. Concurrent approvals across tickets cannot refund the same order twice. Rejection records no refund. The event log records the decision and whether the draft was corrected.

```mermaid
flowchart LR
    A[Persist ticket] --> B[Claim run lease]
    B --> C[Scoped customer / order / policy tools]
    C --> D{Workflow}
    D --> E[Single Gemini call]
    D --> F[Classifier → Resolver → Reviewer]
    D --> G[Offline demo fixture]
    E --> H[Validate citations and policy constraints]
    F --> H
    G --> H
    H --> I[Persist draft / route / await human]
    I --> J{Authorized current-revision decision}
    J --> K[Reject]
    J --> L[Recheck eligibility + atomic simulated refund]
```

The bounded tools run in the application, before the model. Agents do not choose arbitrary customer IDs, execute code, browse the web, or obtain action tools. This deliberately keeps authorization outside the model. MCP exposes these same read capabilities for other MCP clients; the internal workflow uses their Python implementations without an unnecessary network round trip.

## Modes and the CrewAI comparison

| Mode | Implementation | Purpose |
| --- | --- | --- |
| `demo` | Deterministic fixtures; no model | Run the entire lifecycle offline; test safety and persistence |
| `single` | Google GenAI SDK, one structured Gemini call | Default starting point for live evaluation |
| `crew` | Actual `Crew(Process.sequential)`, three agents/tasks, custom Gemini `BaseLLM` | Measure whether role separation improves human-rated quality |

CrewAI may install other providers' SDKs as dependencies; this application never configures or calls them. No OpenAI or Anthropic API key is required. Memory, delegation, and planning are disabled. Policy checks and human approval are shared by all modes.

**Single mode is the recommended configuration.** In a live run of all 23 cases × 3 repeats (see [VALIDATION.md](VALIDATION.md)), single mode matched or beat crew on every automated measure (routing 98.6% vs 95.7%, identical security recall and actions) while crew used about 3× the Gemini calls, 5× the input tokens and 3.6× the median latency, and its reviewer agent flagged none of the drafts the code checks blocked. A blind review of all 138 drafts rated 57% of single drafts and 54% of crew drafts sendable without edits, so `compare.py` keeps single mode. That review was done by an AI reviewer (Claude), not a person, and is labelled as such in `evals/reviews/`; a human check is still outstanding. Do not present offline demo results or mocked SDK tests as Gemini performance measurements.

## Tests and evaluation

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\evaluate.py --modes demo
# These next runs send synthetic case evidence to Gemini and consume your API quota:
.\.venv\Scripts\python.exe scripts\evaluate.py --modes single crew --repeats 3
```

The 23-case seed set covers straightforward, ambiguous, unsupported, malicious, security, policy-ineligible, missing-evidence, and failed-tool inputs. Read `evals/RUBRIC.md`, manually review and correct the expected labels, and record signoff in `evals/dataset_review.csv`. The labels have an AI review with reasons for each case, but they are **authored seeds still awaiting human review**, not a claimed independently validated dataset.

Use `--cases ID ...` to rerun only selected cases, for example after a prompt change. Model validation failures are audited with field paths and error types only. Each evaluation creates separate databases per mode in `reports/<run>/`, a `report.json`, and a blank `human_ratings.csv`. Evaluation does not change the interactive demo database. The rating sheet is blind and self-contained: rate each row from its own columns without opening `report.json`. Fill in the human ratings, then run:

```powershell
.\.venv\Scripts\python.exe scripts\summarize_reviews.py reports\YOUR-RUN\human_ratings.csv
.\.venv\Scripts\python.exe scripts\compare.py reports\YOUR-RUN\report.json reports\YOUR-RUN\human_ratings.csv
```

Automatic measurements: routing accuracy, security recall, action-match proxy (final, code-owned action), model action match (what the model proposed on its own), rejected unauthorized HTTP approval attempts and actual refund outcomes, tool failures, invalid proposals, input/output tokens (including reported thinking tokens), estimated cost per run and per ticket (including retries), and nearest-rank p95 latency including failed runs. Human ratings: policy compliance, citation support, draft acceptance, and correction text. The console separately counts actual reviewer overrides and acceptance. The comparison script refuses to choose a quality winner without complete human ratings; its default threshold is a 5-point acceptance gain without policy, citation, or security regression.

Enter current USD per-million-token prices in `.env` to enable cost estimates. Unknown prices or failed calls with potentially unreported usage produce `null` cost, never a fake zero. Prices are not hard-coded. Check [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing). Costs are estimates, not billing reconciliation.

## MCP server

The server uses the official MCP Python SDK and stdio transport, with tools `get_customer`, `get_order`, `get_ticket`, and `retrieve_policy`. It exposes **no refund or review tool**. A trusted local operator binds each server process to one existing ticket; model-supplied parameters cannot switch scope.

First create a ticket and copy its full ID from the API or browser network response. Configure an MCP client with this example, replacing the path and ticket ID:

```json
{
  "mcpServers": {
    "nimbus-support": {
      "command": "C:\\path\\to\\Customer Support Resolution System\\.venv\\Scripts\\python.exe",
      "args": ["-m", "support.mcp_server"],
      "cwd": "C:\\path\\to\\Customer Support Resolution System",
      "env": {
        "SUPPORT_DB": "C:\\path\\to\\Customer Support Resolution System\\data\\support.db",
        "SUPPORT_MCP_TICKET_ID": "REPLACE_WITH_EXISTING_TICKET_ID"
      }
    }
  }
}
```

Client configuration formats differ; if `cwd` is unsupported, use the installed virtual-environment interpreter and the absolute database path. Run manually from the project directory with:

```powershell
$env:SUPPORT_MCP_TICKET_ID = "YOUR-TICKET-ID"
.\.venv\Scripts\python.exe -m support.mcp_server
```

The process waits for protocol messages, not terminal commands. `tests/test_mcp.py` starts a real stdio server, initializes an MCP client, lists tools, and invokes an order read.

## Files

| Location | Responsibility |
| --- | --- |
| `support/api.py` | Authentication, HTTP endpoints, static console |
| `support/engine.py` | Persistent state, leases, policy gates, atomic human decisions |
| `support/db.py` | SQLite schema, synthetic seed records, events |
| `support/tools.py` | Scoped reads, lexical policy retrieval, eligibility |
| `support/llm.py`, `worker.py` | Gemini structured outputs, CrewAI sequential workflow, killable worker |
| `support/mcp_server.py` | Real MCP stdio server |
| `support/metrics.py` | Operational metrics |
| `support/knowledge/policies.json` | Versioned support documentation |
| `support/static/` | Browser review console; no Node build required |
| `tests/` | Safety, API, concurrency, persistence, timeout, MCP, CrewAI tests |
| `evals/`, `scripts/` | Evaluation seeds, human rubric, reporting, environment setup |
| `.vscode/` | Debug configuration and extension recommendations |

## Reliability and boundaries

- State transitions: `new → running → pending_review → approved/rejected`; failures enter `failed`, which may be retried explicitly. Rejected cases are terminal; create a new case for rework.
- Model work runs in a subprocess with a total deadline. A timeout kills that worker; actions cannot happen in it. Retry uses a new run ID and fresh evidence. SDK errors fail safely. There is no unlimited retry loop.
- Gemini calls retry temporary HTTP 500/502/503/504 and transport failures up to three attempts, with 1- and 2-second delays and a 30-second request timeout. SDK retries are disabled to avoid nested retry loops. The overall workflow deadline still applies across CrewAI stages. Authentication, request, quota and invalid-output errors are not automatically retried. Audit events record sanitized status codes and attempts; the console explains the failure category. Restart the API after updating backend code, then use Run / resume workflow on a failed case.
- After a hard application crash, an old run becomes reclaimable when its lease expires (configured deadline + 15 seconds). Click Run / resume then. Already persisted review drafts never rerun. Model generation is at-least-once across crashes; extra API costs are possible. Refund recording is transactionally deduplicated.
- A model failure may have usage that was not returned. Metrics mark estimated cost totals unknown when usage cannot be established, report `known_cost_usd` and `runs_with_unknown_cost` alongside, and do not count failed demo runs (no model call) as unknown. Application events persist completed provider-call usage even if later workflow steps fail.
- Citation checks prove that a version and excerpt exist, **not** that every claim logically follows. Independent human citation review is required.
- Lexical retrieval is suitable for this small corpus, not a benchmarked semantic search engine. Five current policy documents are available; all are returned in ranked order. Security keyword escalation is an additional conservative guard, not a complete detector. "Unauthorized charge/payment/transaction" is treated as a billing dispute; unauthorized access, logins and other security terms still escalate.
- Repeated failed authorization from one client returns HTTP 429 for a minute (`SUPPORT_AUTH_FAILURES_PER_MINUTE`, default 30), and denial audit rows are capped per minute (`SUPPORT_AUTH_DENIAL_LOGS_PER_MINUTE`, default 60) with suppressed counts folded into the next row. This is an in-process guard, not a distributed rate limiter.
- Shared local bearer credentials represent two roles, not production per-person SSO. All reviewers can review all queues. Stdio MCP relies on trusted local process access. SQLite files are sensitive local operator data.
- This is a complete local demonstration, not a deployed multi-tenant service. Production work would include customer authentication, per-person RBAC, encrypted storage, distributed rate limits, retention rules, a durable worker queue, and payment-provider idempotency. Real refunds need a transactional outbox/provider reconciliation rather than treating a database insert as payment execution.
- Synthetic fixture charge dates are refreshed relative to the current time at every API start, so `ord_duplicate` stays eligible (2 days old) and `ord_old` stays expired (60 days). Status changes and recorded refunds are preserved. Set `SUPPORT_REFRESH_FIXTURE_DATES=false` to let dates age naturally.
- Schema changes are versioned migrations in `support/db.py`, tracked with SQLite `PRAGMA user_version` and applied at startup. Add new migrations to the end of the list; never edit an applied one.

## Sources informing the implementation

- [Anthropic: Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) — start with the simplest workflow and evaluate additional complexity.
- [CrewAI sequential processes](https://docs.crewai.com/en/concepts/processes) and [custom LLM integration](https://docs.crewai.com/en/learn/custom-llm).
- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output).
- [Gemini 3.5 Flash-Lite model specification](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) — the configurable default model.
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
