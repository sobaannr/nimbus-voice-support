# Voice validation — October 5, 2026

Windows x64, Python 3.12.10, isolated `.venv-voice`. Exact installed versions are in `requirements-voice-lock.txt` (Windows environment snapshot). Core versions: LiveKit Agents 1.8.4, LiveKit Google plugin 1.8.4, Google GenAI 2.28.0, Twilio 9.11.2. The original `.venv` and its CrewAI environment were preserved.

- Combined suite: **60 passed, 1 skipped**, 19.70 seconds. CrewAI's optional test is skipped in the voice environment; it was tested in the original environment (see VALIDATION.md).
- The real LiveKit SDK constructs the agent, all five function-tool schemas, Gemini native-audio configuration and AgentSession without a network call. Windows import requires the venv-local C++ runtime DLL directory supplied by `support.voice`.
- `python -m support.voice.agent --help` succeeds, including after startup-error cleanup was added.
- Browser JavaScript bundles successfully with esbuild; the generated bundle is included.
- FastAPI smoke requests return HTTP 200 for `/voice`, its JavaScript and CSS, and `/api/voice/config`.
- `docker compose config --quiet` passes. Docker Desktop's daemon was unavailable, so the Docker image and containers were not built/run here.
- Tests exercise caller capability isolation, JWT room scope, reviewer authorization, cross-customer rejection, speech/button consent, interrupted/ambiguous confirmation, offer expiry, duplicate and concurrent confirmation, worker leases and fencing, persisted history, security routing, scoped tools, timeouts/circuit breaking, latency calculations, and Twilio signature/destination checks.

No credentialed microphone call, acoustic barge-in measurement, human audio takeover, SIP call or external deployment was performed. No live audio latency, cost, acceptance rate or spoken-policy accuracy is claimed. `evals/voice_manual.csv` lists the scenarios to review with configured services. Those rows are explicitly unreviewed.
