FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SUPPORT_DB=/app/data/support.db
WORKDIR /app
COPY pyproject.toml README.md ./
COPY support ./support
RUN pip install --no-cache-dir '.[voice,phone]' && useradd --create-home --uid 10001 nimbus && mkdir /app/data && chown nimbus /app/data
USER nimbus
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "support.api:app", "--host", "0.0.0.0", "--port", "8000"]
