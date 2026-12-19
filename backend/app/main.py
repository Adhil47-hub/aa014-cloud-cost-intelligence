"""AA014 - Cloud Cost Anomaly Review Intelligence (FastAPI application)."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router

APP_VERSION = "1.2.0"

# Local development origins (Vite dev server and Vite preview).
DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


def is_valid_origin(origin: str) -> bool:
    """True only for a plain http(s) origin such as https://app.example.test.

    An origin must have a scheme, a hostname, and an optional port. It must
    not contain a path, query string, fragment, or credentials.
    """
    if not origin or any(ch.isspace() for ch in origin):
        return False
    try:
        parsed = urlsplit(origin)
        parsed.port  # Raises ValueError for an invalid port.
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if not parsed.netloc or not parsed.hostname:
        return False
    if parsed.username is not None or parsed.password is not None:
        return False
    if parsed.path or parsed.query or parsed.fragment:
        return False
    return True


def allowed_origins() -> list[str]:
    """Local development origins plus valid origins from AA014_CORS_ORIGINS.

    The environment variable holds a comma-separated list of browser origins
    (for example the Vercel frontend origin). Entries are trimmed, trailing
    slashes are removed, and invalid entries and wildcards are ignored so the
    API never allows every origin.
    """
    origins = list(DEFAULT_CORS_ORIGINS)
    raw = os.getenv("AA014_CORS_ORIGINS", "")
    for entry in raw.split(","):
        origin = entry.strip().rstrip("/")
        if origin == "*" or not is_valid_origin(origin):
            continue
        if origin not in origins:
            origins.append(origin)
    return origins


def server_port() -> int:
    """Listening port from PORT (Render), defaulting to 8000 locally."""
    raw = os.getenv("PORT", "8000").strip() or "8000"
    return int(raw)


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
    allow_origins=allowed_origins(),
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


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=server_port())
