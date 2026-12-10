
from uuid import uuid4

from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext


def build_context(event: CostEvent) -> WorkflowContext:
    workflow_id = f"WF-{uuid4().hex[:8].upper()}"

    context = WorkflowContext(
        workflow_id=workflow_id,
        cost_event=event
    )

    return context
