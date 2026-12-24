"""Workflow adapter for AA014 (LangGraph orchestration, Phases 2.1 to 2.3).

Sequence (Product Bible section 14, implemented as a LangGraph StateGraph in
``app.services.workflow_graph``):

business input -> context -> Cost Intake Agent -> Variance Agent ->
Ownership & Tagging Agent -> Budget & Change Agent -> FinOps Decision Agent ->
deterministic route (Phase 2.2) -> controlled LLM explanation enhancement
(Phase 2.3, bounded and fallback-safe) -> explanation -> audit.

This module keeps the existing public adapters (``run_workflow``,
``run_scenario``, ``summarise``). Sequencing, node guards, deterministic
routing, the LLM enhancement node and graph trace live in the compiled graph;
business logic stays in the agents and deterministic services.
"""

from __future__ import annotations

from app.config import FinOpsPolicy, get_policy
from app.models.catalog import WorkflowSummary
from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext
from app.services.llm_service import LLMSettings
from app.services.sample_data import get_scenario
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE, AuditStore, WorkflowStore
from app.services.workflow_graph import context_from_state, run_workflow_graph


def run_workflow(
    event: CostEvent,
    *,
    policy: FinOpsPolicy | None = None,
    scenario_id: str | None = None,
    workflow_store: WorkflowStore | None = None,
    audit_store: AuditStore | None = None,
    llm_settings: LLMSettings | None = None,
) -> WorkflowContext:
    """Execute one complete workflow through the compiled LangGraph graph."""
    final_state = run_workflow_graph(
        event,
        policy=policy or get_policy(),
        scenario_id=scenario_id,
        workflow_store=workflow_store or WORKFLOW_STORE,
        audit_store=audit_store or AUDIT_STORE,
        llm_settings=llm_settings,
    )
    return context_from_state(final_state)


def run_scenario(
    scenario_id: str,
    *,
    policy: FinOpsPolicy | None = None,
    workflow_store: WorkflowStore | None = None,
    audit_store: AuditStore | None = None,
    llm_settings: LLMSettings | None = None,
) -> WorkflowContext | None:
    """Run one of the seeded sample scenarios. Returns None if it is unknown."""
    scenario = get_scenario(scenario_id)
    if scenario is None:
        return None
    return run_workflow(
        scenario.event,
        policy=policy,
        scenario_id=scenario.scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
        llm_settings=llm_settings,
    )


def summarise(context: WorkflowContext) -> WorkflowSummary:
    decision = context.final_recommendation
    return WorkflowSummary(
        workflow_id=context.workflow_id,
        scenario_id=context.scenario_id,
        resource_id=context.cost_event.resource_id,
        resource_name=context.cost_event.resource_name,
        status=context.status,
        decision_status=decision.decision_status if decision else None,
        actions=decision.actions if decision else [],
        priority=decision.priority if decision else None,
        triggered_rules=decision.triggered_rules if decision else [],
        submitted_at=context.submitted_at,
        completed_at=context.completed_at,
        audit_reference=context.audit_reference,
    )
