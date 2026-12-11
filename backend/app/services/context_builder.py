"""Context builder: turns a validated business input into a workflow context."""

from __future__ import annotations

from uuid import uuid4

from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext


def new_workflow_id() -> str:
    return f"WF-{uuid4().hex[:8].upper()}"


def build_context(
    event: CostEvent,
    scenario_id: str | None = None,
    workflow_id: str | None = None,
) -> WorkflowContext:
    """Create the run-scoped shared workflow context for one execution."""
    return WorkflowContext(
        workflow_id=workflow_id or new_workflow_id(),
        scenario_id=scenario_id,
        cost_event=event,
    )
