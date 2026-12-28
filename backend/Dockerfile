FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ANONYMIZED_TELEMETRY=False \
    PYTHONPATH=/app:/app/shared:/app/backend:/app/worker

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    "chromadb==1.0.9" "posthog<6" "langgraph==0.4.3" "langchain-core==0.3.58" "python-dotenv==1.2.5"

COPY shared /app/shared
COPY backend /app/backend
COPY worker /app/worker
COPY tracepilot_dual /app/tracepilot_dual
COPY runbooks /app/runbooks
COPY samples /app/samples
COPY ml_models /app/ml_models
COPY evaluation /app/evaluation

RUN python /app/samples/generate_samples.py && mkdir -p /data/private_uploads /data/chroma_data

EXPOSE 8000
CMD ["sh", "-c", "cd /app/backend && alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
