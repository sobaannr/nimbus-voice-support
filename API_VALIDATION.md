# Authenticated API checks — October 13, 2026

Credentials were saved to the local ignored `.env`; no credentials are included here.

- LiveKit authenticated room-list request: passed.
- LiveKit `nimbus-voice` worker registration: passed. The temporary verification worker was then stopped.
- Gemini configured text model: returned a response.
- Gemini configured Live model: returned 37,470 bytes of generated audio for a synthetic text greeting. This verifies live audio output, not microphone STT or acoustic interruption.
- Live synthetic duplicate-charge workflow in an isolated report database: reached `pending_review`, routed to billing, supplied two citations, had no policy-validation violations and executed zero refunds. The model proposed no refund in this run.
- Live testing found that the Gemini SDK's `response_schema` conversion emitted unsupported `additional_properties` fields. The application now sends the Pydantic JSON schema using `response_json_schema` and still validates the returned response with Pydantic.

Rerun connectivity checks with `.\.venv-voice\Scripts\python.exe scripts/check_services.py`. It makes a small text request and a generated-audio request and writes credential-free status to `reports/service-check.json`. These consume provider quota. A passing check does not establish end-to-end browser audio, caller transcription, barge-in, human takeover or Twilio phone operation.

Browser microphone and real telephone acceptance checks remain as listed in VOICE.md. Twilio credentials were not supplied. CrewAI's optional dependency is absent in the isolated voice environment.

## CrewAI repair — October 13, 2026

Installed CrewAI 1.15.27 into `.venv-voice` alongside voice/phone dependencies; `pip check` reports no broken requirements. The Windows dependency snapshot was refreshed in `requirements-voice-lock.txt`.

Ran `scripts/check_crew.py` against real Gemini using a synthetic hacked-account report in an isolated database: three model calls, classifier route `security`, resolver action `none`, reviewer policy/citation checks true, no deterministic validation violations, state `pending_review`, zero refunds. This supersedes the missing-CrewAI limitation above. Existing application tickets were not modified.

Missing CrewAI now produces an actionable message rather than the generic model-worker error. The voice timeout test now controls async scheduling instead of assuming Windows starts every worker thread within ten milliseconds.
