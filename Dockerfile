FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AURA_CACHE_DIR=/data/.aura_cache \
    AURA_STUDIO_DIR=/data/.aura_studio

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    libsndfile1 \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend /app/backend
COPY samples /app/samples
COPY packages /app/packages

RUN pip install --no-cache-dir --no-deps -e /app/backend && \
    mkdir -p /data/.aura_cache /data/.aura_studio

EXPOSE 8000

CMD ["sh", "-c", "uvicorn aura.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
