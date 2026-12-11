"""Workflow orchestrator for AA014.

Sequence (Product Bible section 14):
business input -> context -> Cost Intake Agent -> Variance Agent ->
Ownership & Tagging Agent -> Budget & Change Agent -> FinOps Decision Agent ->
explanation -> audit.

The orchestrator owns sequencing and error handling only. Business logic
stays in the agents.
"""

from __future__ import annotations

from datetime import datetime, timezone
from time import perf_counter

from app.agents.budget_change_agent import (
    AGENT_NAME as BUDGET_AGENT,
    build_change_context,
    run_budget_change_check,
)
from app.agents.cost_intake_agent import AGENT_NAME as INTAKE_AGENT, run_cost_intake
from app.agents.finops_decision_agent import (
    AGENT_NAME as DECISION_AGENT,
    run_finops_decision,
)
from app.agents.ownership_tagging_agent import (
    AGENT_NAME as OWNERSHIP_AGENT,
    run_ownership_check,
)
from app.agents.variance_agent import AGENT_NAME as VARIANCE_AGENT, run_variance_analysis
from app.config import FinOpsPolicy, get_policy
from app.models.agent_outputs import ValidationOutput
from app.models.catalog import WorkflowSummary
from app.models.cost_event import CostEvent
from app.models.workflow_context import AgentTrace, WorkflowContext
from app.services.audit_service import record_audit
from app.services.context_builder import build_context
from app.services.explanation_service import build_explanation
from app.services.sample_data import get_scenario
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE, AuditStore, WorkflowStore


def _append_trace(
    context: WorkflowContext,
    *,
    step: int,
    agent: str,
    status: str,
    summary: str,
    output: dict | None,
    started: float,
) -> None:
    context.agent_outputs.append(
        AgentTrace(
            step=step,
            agent=agent,
            status=status,  # type: ignore[arg-type]
            summary=summary,
            output=output,
            duration_ms=round((perf_counter() - started) * 1000, 3),
        )
    )


def _summary_line(validation: ValidationOutput) -> str:
    if validation.is_valid:
        return (
            f"Input accepted for a {validation.period_days}-day cost period; "
            "all required fields passed validation."
        )
    return f"Input rejected with {len(validation.errors)} validation error(s)."


def _finalise(
    context: WorkflowContext,
    policy: FinOpsPolicy,
    workflow_store: WorkflowStore,
    audit_store: AuditStore,
) -> WorkflowContext:
    """Run the decision agent, build the explanation, write the audit record."""
    started = perf_counter()
    try:
        decision = run_finops_decision(context, policy)
        context.final_recommendation = decision
        context.errors.extend(
            reason
            for reason in decision.reasons
            if decision.decision_status != "RECOMMENDED"
            and reason not in context.errors
        )
        _append_trace(
            context,
            step=len(context.agent_outputs) + 1,
            agent=DECISION_AGENT,
            status="COMPLETED",
            summary=(
                "Recommendation: " + ", ".join(decision.actions)
                if decision.actions
                else f"No recommendation ({decision.decision_status})."
            ),
            output=decision.model_dump(mode="json"),
            started=started,
        )
    except Exception as exc:  # pragma: no cover - defensive
        context.errors.append(f"FinOps Decision Agent failed: {exc}")
        _append_trace(
            context,
            step=len(context.agent_outputs) + 1,
            agent=DECISION_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )

    context.explanation = build_explanation(context)
    context.completed_at = datetime.now(timezone.utc)

    record = record_audit(context, policy, audit_store)
    context.audit_reference = record.audit_id
    workflow_store.save(context)
    return context


def run_workflow(
    event: CostEvent,
    *,
    policy: FinOpsPolicy | None = None,
    scenario_id: str | None = None,
    workflow_store: WorkflowStore | None = None,
    audit_store: AuditStore | None = None,
) -> WorkflowContext:
    """Execute one complete workflow for a cost event."""
    policy = policy or get_policy()
    wf_store = workflow_store or WORKFLOW_STORE
    aud_store = audit_store or AUDIT_STORE
    context = build_context(event, scenario_id=scenario_id)

    # Step 1 - Cost Intake Agent
    started = perf_counter()
    try:
        validated_event, validation = run_cost_intake(event, policy)
        context.validation_result = validation
        context.validated_event = validated_event
        _append_trace(
            context,
            step=1,
            agent=INTAKE_AGENT,
            status="COMPLETED",
            summary=_summary_line(validation),
            output=validation.model_dump(mode="json"),
            started=started,
        )
    except Exception as exc:  # pragma: no cover - defensive
        context.errors.append(f"Cost Intake Agent failed: {exc}")
        _append_trace(
            context,
            step=1,
            agent=INTAKE_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )

    if context.validated_event is None or context.validation_result is None:
        context.status = "INVALID_INPUT"
        if context.validation_result is not None:
            context.errors.extend(
                message
                for message in context.validation_result.errors
                if message not in context.errors
            )
        return _finalise(context, policy, wf_store, aud_store)

    validated = context.validated_event

    # Step 2 - Variance Agent
    started = perf_counter()
    try:
        context.variance_metrics = run_variance_analysis(validated, policy)
        variance = context.variance_metrics
        _append_trace(
            context,
            step=2,
            agent=VARIANCE_AGENT,
            status="COMPLETED",
            summary=(
                f"{variance.direction} of {variance.percentage_variance:+.2f}% "
                f"({variance.absolute_variance:,.2f} "
                f"{validated.currency}), severity {variance.severity}."
            ),
            output=variance.model_dump(mode="json"),
            started=started,
        )
    except Exception as exc:  # pragma: no cover - defensive
        context.errors.append(f"Variance Agent failed: {exc}")
        _append_trace(
            context,
            step=2,
            agent=VARIANCE_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )

    # Step 3 - Ownership & Tagging Agent
    started = perf_counter()
    try:
        context.ownership_status = run_ownership_check(validated, policy)
        ownership = context.ownership_status
        _append_trace(
            context,
            step=3,
            agent=OWNERSHIP_AGENT,
            status="COMPLETED",
            summary=(
                "Ownership and tags complete."
                if ownership.is_compliant
                else "Missing metadata: "
                + (", ".join(ownership.missing_metadata) or "none")
            ),
            output=ownership.model_dump(mode="json"),
            started=started,
        )
    except Exception as exc:  # pragma: no cover - defensive
        context.errors.append(f"Ownership & Tagging Agent failed: {exc}")
        _append_trace(
            context,
            step=3,
            agent=OWNERSHIP_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )

    # Step 4 - Budget & Change Agent
    started = perf_counter()
    try:
        context.budget_flags = run_budget_change_check(validated, policy)
        context.change_context = build_change_context(validated, context.budget_flags)
        budget = context.budget_flags
        _append_trace(
            context,
            step=4,
            agent=BUDGET_AGENT,
            status="COMPLETED",
            summary=(
                f"Budget utilisation {budget.budget_utilisation_percent:.2f}%; "
                + (
                    f"breach of {budget.budget_excess:,.2f} {validated.currency}"
                    if budget.budget_breached
                    else "no breach"
                )
                + (
                    f"; planned change {budget.change_reference or 'without reference'}"
                    if budget.planned_change
                    else "; no planned change"
                )
            ),
            output=budget.model_dump(mode="json"),
            started=started,
        )
    except Exception as exc:  # pragma: no cover - defensive
        context.errors.append(f"Budget & Change Agent failed: {exc}")
        _append_trace(
            context,
            step=4,
            agent=BUDGET_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )

    if any(
        value is None
        for value in (
            context.variance_metrics,
            context.ownership_status,
            context.budget_flags,
        )
    ):
        context.status = "FAILED"
        return _finalise(context, policy, wf_store, aud_store)

    context.status = "COMPLETED"
    return _finalise(context, policy, wf_store, aud_store)


def run_scenario(
    scenario_id: str,
    *,
    policy: FinOpsPolicy | None = None,
    workflow_store: WorkflowStore | None = None,
    audit_store: AuditStore | None = None,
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
