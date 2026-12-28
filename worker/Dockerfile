FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANONYMIZED_TELEMETRY=False \
    PYTHONPATH=/app:/app/shared:/app/backend:/app/worker

COPY worker/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    "chromadb==1.0.9" "posthog<6"

COPY shared /app/shared
COPY backend /app/backend
COPY worker /app/worker
COPY tracepilot_dual /app/tracepilot_dual
COPY runbooks /app/runbooks
COPY samples /app/samples
COPY ml_models /app/ml_models
COPY evaluation /app/evaluation

RUN mkdir -p /data/private_uploads /data/chroma_data

CMD ["python", "-m", "app_worker.main"]
