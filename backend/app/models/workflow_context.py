from pydantic import BaseModel, Field

from app.models.cost_event import CostEvent
from app.models.agent_outputs import (
    ValidationOutput,
    VarianceOutput,
    OwnershipOutput,
    BudgetChangeOutput,
    DecisionOutput,
)


class WorkflowContext(BaseModel):
    workflow_id: str

    # Original and validated input
    cost_event: CostEvent
    validated_event: CostEvent | None = None
    validation_result: ValidationOutput | None = None

    # Individual agent results
    variance_metrics: VarianceOutput | None = None
    ownership_status: OwnershipOutput | None = None

    # Budget and change findings
    budget_flags: BudgetChangeOutput | None = None
    change_context: dict = Field(default_factory=dict)

    # Workflow tracking
    agent_outputs: list[dict] = Field(default_factory=list)
    final_recommendation: DecisionOutput | None = None

    explanation: dict = Field(default_factory=dict)
    audit_reference: str | None = None
    errors: list[str] = Field(default_factory=list)