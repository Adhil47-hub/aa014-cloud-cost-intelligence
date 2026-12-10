from fastapi import FastAPI

app = FastAPI(
    title="AA014 - Cloud Cost Anomaly Intelligence",
    description="Cloud FinOps anomaly review system",
    version="1.0.0"
)


@app.get("/")
def root():
    return {
        "message": "AA014 Cloud Cost Intelligence API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }