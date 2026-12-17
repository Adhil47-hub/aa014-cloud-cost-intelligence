# AA014 backend - FastAPI + deterministic five-agent workflow.
# The application uses only in-memory stores and seeded Python data, so the
# image needs no database, volume or local data directory.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so Docker can reuse this layer.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code (see .dockerignore for exclusions).
COPY app ./app

EXPOSE 8000

# Existing health endpoint: GET /health -> {"status": "healthy", ...}
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

# Bind to 0.0.0.0 inside the container so the frontend service can reach it.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
