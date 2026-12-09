FROM python:3.12-slim
# Optional extras. Add crew for CrewAI mode: docker compose build --build-arg EXTRAS=voice,phone,crew
ARG EXTRAS=voice,phone
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SUPPORT_DB=/app/data/support.db
WORKDIR /app
COPY pyproject.toml README.md ./
COPY support ./support
RUN pip install --no-cache-dir ".[${EXTRAS}]" && useradd --create-home --uid 10001 nimbus && mkdir /app/data && chown nimbus /app/data
USER nimbus
EXPOSE 8000
# Proxy headers let the failed-authorization throttle see real client addresses behind Caddy.
# Port 8000 is published only on the host loopback (see compose.yaml).
CMD ["python", "-m", "uvicorn", "support.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
