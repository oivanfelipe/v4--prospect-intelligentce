# Contexto de build: raiz do repositório (ver infra/docker-compose.yml)
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 V4SI_KNOWLEDGE_SEED_DIR=/app/knowledge_seed
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir ".[ads]"
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/templates ./templates
COPY docs/knowledge ./knowledge_seed
RUN useradd -m -u 10001 app && mkdir -p /app/data && chown -R app /app/data
USER app
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
