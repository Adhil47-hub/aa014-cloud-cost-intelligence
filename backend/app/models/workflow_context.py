"""Run-scoped shared workflow context for AA014."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.agent_outputs import (
    BudgetChangeOutput,
    DecisionOutput,
    OwnershipOutput,
    ValidationOutput,
    VarianceOutput,
)
from app.models.cost_event import CostEvent
from app.models.explanation import Explanation


class AgentTrace(BaseModel):
    """One recorded agent execution. Provides traceability in the UI and audit."""

    step: int
    agent: str
    status: Literal["COMPLETED", "SKIPPED", "FAILED"]
    summary: str = ""
    output: dict[str, Any] | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float = 0.0


class WorkflowContext(BaseModel):
    """Shared, run-scoped state. One instance per workflow, never global."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    scenario_id: str | None = None
    status: Literal["PENDING", "COMPLETED", "INVALID_INPUT", "FAILED"] = "PENDING"

    # Original and validated input
    cost_event: CostEvent
    validated_event: CostEvent | None = None
    validation_result: ValidationOutput | None = None

    # Individual agent results
    variance_metrics: VarianceOutput | None = None
    ownership_status: OwnershipOutput | None = None

    # Budget and change findings
    budget_flags: BudgetChangeOutput | None = None
    change_context: dict[str, Any] = Field(default_factory=dict)

    # Workflow tracking
    agent_outputs: list[AgentTrace] = Field(default_factory=list)
    final_recommendation: DecisionOutput | None = None

    explanation: Explanation | None = None
    audit_reference: str | None = None
    errors: list[str] = Field(default_factory=list)

    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None

    @property
    def agent_sequence(self) -> list[str]:
        return [trace.agent for trace in self.agent_outputs]
