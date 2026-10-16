# Gemini failure handling

The reported case showed successful customer, order and knowledge reads followed by a Gemini ServerError. Both single and CrewAI modes use the same model adapter. Previously, a provider failure surfaced as a generic model-worker error.

## Changes

- Retry HTTP 500, 502, 503 and 504 and transport/timeouts, with a maximum of three attempts per generation and delays of 1 and 2 seconds.
- Disable SDK retries to avoid nested retry amplification. Individual requests have a 30-second timeout; the existing overall workflow deadline remains enforced by the parent process.
- Do not retry credential, permission, invalid-request, quota or malformed-output failures automatically.
- Persist safe failure categories, HTTP status and attempt numbers; record each scheduled retry. Never expose provider exception bodies or subprocess stderr to the console.
- Show a specific error in the console, with error styling, and preserve the saved case for explicit retry.
- Keep human review and refund authorization unchanged. Failed attempts can have unreported usage, so existing unknown-cost handling still applies.

## Verification

- Full regression suite: 67 passed, 35 upstream deprecation warnings, 58.93 seconds.
- Added tests for recovery after two 503 responses, exhaustion after three 504 responses, no retries for 403/429, secret-safe audit output and actionable worker failure messages.
- Live single-Gemini billing case: pending_review, no policy violations, zero refunds. Report: reports/retry-single-65baf316/report.json.
- Live CrewAI security case: three successful calls, pending_review, policy/citation checks true, no violations, zero refunds. Report: reports/crew-check-6909ed9b/report.json.
- Browser JavaScript syntax check passed.

Provider outages can still exhaust bounded retries. Passing live checks establish those runs succeeded, not permanent service availability. No existing customer ticket was rerun or approved during these isolated checks.

## Apply locally

1. In the terminal running the API, press Ctrl+C.
2. From the project root run:

   ```powershell
   .\.venv-voice\Scripts\python.exe -m uvicorn support.api:app --host 127.0.0.1 --port 8000
   ```

3. Hard-refresh the browser with Ctrl+F5 and enter the operator credential again.
4. Select the existing failed case and click Run / resume workflow. A new ticket is unnecessary.
