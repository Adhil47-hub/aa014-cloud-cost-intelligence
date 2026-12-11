"""Helpers for the AA014 test suite."""

from __future__ import annotations

from app.agents.budget_change_agent import run_budget_change_check
from app.agents.cost_intake_agent import run_cost_intake
from app.agents.ownership_tagging_agent import run_ownership_check
from app.agents.variance_agent import run_variance_analysis
from app.config import FinOpsPolicy
from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext
from app.services.context_builder import build_context


def make_context(event: CostEvent, policy: FinOpsPolicy) -> WorkflowContext:
    """Run the four domain agents and return the populated context.

    This avoids running the orchestrator when a test only needs the decision
    engine inputs.
    """
    context = build_context(event)
    validated_event, validation = run_cost_intake(event, policy)
    context.validation_result = validation
    context.validated_event = validated_event
    if validated_event is not None:
        context.variance_metrics = run_variance_analysis(validated_event, policy)
        context.ownership_status = run_ownership_check(validated_event, policy)
        context.budget_flags = run_budget_change_check(validated_event, policy)
    return context
