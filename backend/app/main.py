"""AA014 - Cloud Cost Anomaly Review Intelligence (FastAPI application)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router

APP_VERSION = "1.1.0"

app = FastAPI(
    title="AA014 - Cloud Cost Anomaly Review Intelligence",
    description=(
        "Deterministic FinOps anomaly review: cost intake, variance, ownership "
        "and tagging, budget and change checks, then a deterministic decision "
        "with explanation and audit."
    ),
    version=APP_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/", tags=["AA014"])
def root() -> dict:
    return {
        "service": "AA014 Cloud Cost Anomaly Review Intelligence",
        "version": APP_VERSION,
        "docs": "/docs",
        "api": "/api",
    }


@app.get("/health", tags=["AA014"])
def health_check() -> dict:
    return {"status": "healthy", "service": "aa014", "version": APP_VERSION}
