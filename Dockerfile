# Kestrel Nova Policy Q&A — one-command run path for reviewers.
#   docker build -t policy-qa .
#   docker run --env-file .env -p 8000:8000 policy-qa
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

RUN useradd --create-home --uid 10001 appuser && chown appuser /app
COPY --chown=appuser app ./app
COPY --chown=appuser policies ./policies
USER appuser

# Pre-download the embedding model at build time so container start-up is fast and offline-safe.
RUN python -c "from app.config import get_settings as g; from fastembed import TextEmbedding as T; s = g(); T(model_name=s.embed_model, cache_dir=str(s.embed_cache_path))"

EXPOSE 8000
CMD ["python", "-m", "app"]
