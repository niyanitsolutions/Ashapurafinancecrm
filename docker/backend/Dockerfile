FROM python:3.12-slim AS base

WORKDIR /app

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1

COPY backend/pyproject.toml backend/security-constraints.txt ./
COPY backend/app ./app
RUN pip install --no-cache-dir --upgrade "pip==26.3" \
    && pip install --no-cache-dir -c security-constraints.txt . \
    && useradd --uid 10001 --create-home afs \
    && mkdir -p /app/logs /var/lib/afs/voice-recordings \
    && chown -R afs:afs /app/logs /var/lib/afs/voice-recordings

USER afs

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
