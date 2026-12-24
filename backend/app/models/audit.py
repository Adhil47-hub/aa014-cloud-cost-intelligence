"""Audit record model for AA014."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.llm import LLMExecutionMetadata


class AuditRoute(BaseModel):
    """Optional route information recorded for one workflow execution."""

    condition: str
    route: str
    destination: str
    reason: str


class AuditRecord(BaseModel):
    """Immutable record of one workflow execution."""

    audit_id: str
    workflow_id: str
    scenario_id: str | None = None
    executed_at: datetime
    input_reference: dict[str, Any]
    input_hash: str
    policy: dict[str, Any]
    agent_sequence: list[str] = Field(default_factory=list)
    agent_outputs: dict[str, Any] = Field(default_factory=dict)
    triggered_rules: list[str] = Field(default_factory=list)
    final_actions: list[str] = Field(default_factory=list)
    explanation_summary: str = ""
    errors: list[str] = Field(default_factory=list)
    fallback_status: str = "NONE"
    status: str = "COMPLETED"
    route: AuditRoute | None = None
    llm: LLMExecutionMetadata | None = None
