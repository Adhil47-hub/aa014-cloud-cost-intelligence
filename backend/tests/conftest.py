from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import FinOpsPolicy
from app.models.cost_event import CostEvent
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE


def build_event(**overrides) -> CostEvent:
    """Valid baseline cost event used by the tests."""
    payload = {
        "resource_id": "res-test-01",
        "resource_name": "test-vm",
        "resource_type": "Compute",
        "cost_period_start": date(2026, 11, 1),
        "cost_period_end": date(2026, 11, 30),
        "baseline_cost": 10_000,
        "current_cost": 10_200,
        "budget_threshold": 20_000,
        "owner": "platform-team",
        "tags": {
            "environment": "production",
            "team": "platform-team",
            "cost_center": "CC-100",
        },
        "planned_change": False,
    }
    payload.update(overrides)
    return CostEvent(**payload)


@pytest.fixture(autouse=True)
def clean_stores():
    """Keep the in-memory stores isolated between tests."""
    AUDIT_STORE.clear()
    WORKFLOW_STORE.clear()
    yield
    AUDIT_STORE.clear()
    WORKFLOW_STORE.clear()


@pytest.fixture(autouse=True)
def isolated_llm_environment(monkeypatch):
    """Normal tests never call a real LLM or depend on internet access."""
    for name in (
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LLM_ENABLED", "false")
    yield


@pytest.fixture
def policy() -> FinOpsPolicy:
    return FinOpsPolicy()


@pytest.fixture
def make_event():
    return build_event


@pytest.fixture
def event() -> CostEvent:
    return build_event()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)
