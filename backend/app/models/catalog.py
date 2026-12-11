"""API-facing catalogue models: seeded anomalies and sample scenarios."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.agent_outputs import ActionType, Severity
from app.models.cost_event import CostEvent


class MonthlySpend(BaseModel):
    """One historical month of cost for a resource."""

    month: str = Field(description="ISO year-month, for example 2026-06.")
    cost: float


class AnomalyRecord(BaseModel):
    """Seeded anomaly shown in the review list."""

    resource_id: str
    resource_name: str
    resource_type: str
    scenario_id: str | None = None
    description: str = ""
    history: list[MonthlySpend] = Field(default_factory=list)
    event: CostEvent
    expected_actions: list[ActionType] = Field(default_factory=list)


class ScenarioSummary(BaseModel):
    """One reproducible sample scenario from the Product Bible."""

    scenario_id: str
    name: str
    description: str
    expected_actions: list[ActionType] = Field(default_factory=list)
    event: CostEvent


class WorkflowSummary(BaseModel):
    """Compact view of a stored workflow for list screens."""

    workflow_id: str
    scenario_id: str | None = None
    resource_id: str
    resource_name: str
    status: Literal["PENDING", "COMPLETED", "INVALID_INPUT", "FAILED"]
    decision_status: str | None = None
    actions: list[ActionType] = Field(default_factory=list)
    priority: Severity | None = None
    triggered_rules: list[str] = Field(default_factory=list)
    submitted_at: datetime
    completed_at: datetime | None = None
    audit_reference: str | None = None
