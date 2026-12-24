"""LangGraph workflow orchestration for AA014 (Phases 2.1, 2.2 and 2.3).

The graph keeps the Phase 1 business behavior and replaces only the
sequencing mechanism. One compiled ``StateGraph`` runs a fixed shared path,
selects one deterministic route after the decision and then runs one shared
controlled LLM explanation node:

START -> context -> cost_intake -> variance -> ownership_tagging ->
budget_change -> finops_decision
  -> conditional route (Product Bible section 20 and existing outcomes)
  -> llm_explanation (Phase 2.3, bounded and fallback-safe)
  -> explanation_audit -> END

Routing uses the set of decision actions, not a priority order. One action
uses its single route; two or more actions use the shared multi-finding path,
which prepares one follow-up for every action. Each route node builds a
structured ``route_context`` from existing deterministic outputs only.

The FinOps Decision Agent still evaluates every rule, so routing never
suppresses a recommendation and simultaneous findings stay intact. Invalid
input and agent failures are still handled inside nodes with guards; the route
then selects the matching follow-up node. Every route converges on the shared
``llm_explanation`` node and then on the shared ``explanation_audit`` node.
The LLM node only adds validated text to the existing deterministic
explanation; it cannot change decisions, rules, scores, routes or evidence.
Any LLM failure keeps the deterministic explanation.

Each node reuses the existing agents and services, returns explicit state
updates and appends one graph trace entry. The graph state is the run-scoped
shared workflow context for one execution. It is never persisted and it is
not long-term memory.
"""

from __future__ import annotations

import logging
import operator
from datetime import datetime, timezone
from time import perf_counter
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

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
from app.models.agent_outputs import (
    BudgetChangeOutput,
    DecisionOutput,
    OwnershipOutput,
    ValidationOutput,
    VarianceOutput,
)
from app.models.cost_event import CostEvent
from app.models.explanation import Explanation
from app.models.workflow_context import AgentTrace, WorkflowContext
from app.services.audit_service import record_audit
from app.services.context_builder import build_context
from app.services.explanation_service import build_explanation
from app.services.llm_service import (
    LLMSettings,
    enhance_explanation,
    fallback_llm_enhancement,
    load_llm_settings,
    skipped_llm_enhancement,
)
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE, AuditStore, WorkflowStore

logger = logging.getLogger(__name__)

# Stable node identifiers. The order is the fixed linear execution path.
NODE_CONTEXT = "context"
NODE_COST_INTAKE = "cost_intake"
NODE_VARIANCE = "variance"
NODE_OWNERSHIP = "ownership_tagging"
NODE_BUDGET_CHANGE = "budget_change"
NODE_FINOPS_DECISION = "finops_decision"
NODE_LLM_EXPLANATION = "llm_explanation"
NODE_EXPLANATION_AUDIT = "explanation_audit"

NODE_ROUTE_INPUT_REJECTED = "route_input_rejected"
NODE_ROUTE_WORKFLOW_INCOMPLETE = "route_workflow_incomplete"
NODE_ROUTE_TAGGING = "route_tagging"
NODE_ROUTE_ESCALATION = "route_escalation"
NODE_ROUTE_INVESTIGATION = "route_investigation"
NODE_ROUTE_MULTI_FINDING = "route_multi_finding"
NODE_ROUTE_NORMAL_REVIEW = "route_normal_review"

# Nodes that always execute in this fixed order before the conditional edge.
SHARED_NODE_SEQUENCE: tuple[str, ...] = (
    NODE_CONTEXT,
    NODE_COST_INTAKE,
    NODE_VARIANCE,
    NODE_OWNERSHIP,
    NODE_BUDGET_CHANGE,
    NODE_FINOPS_DECISION,
)

# Stable route identifiers (Product Bible section 20 and existing outcomes).
ROUTE_INPUT_REJECTED = "input_rejected"
ROUTE_WORKFLOW_INCOMPLETE = "workflow_incomplete"
ROUTE_TAGGING_PATH = "tagging_path"
ROUTE_ESCALATION_PATH = "escalation_path"
ROUTE_INVESTIGATION_PATH = "investigation_path"
ROUTE_MULTI_FINDING_PATH = "multi_finding_path"
ROUTE_NORMAL_REVIEW_PATH = "normal_review_path"

# Condition codes reported in the route trace and logs.
CONDITION_INPUT_REJECTED = "INPUT_REJECTED"
CONDITION_WORKFLOW_INCOMPLETE = "WORKFLOW_INCOMPLETE"
CONDITION_TAG_GAP = "TAG_GAP"
CONDITION_BUDGET_BREACH = "BUDGET_BREACH"
CONDITION_LARGE_UNEXPLAINED = "LARGE_UNEXPLAINED"
CONDITION_MULTI_FINDING = "MULTI_FINDING"
CONDITION_NORMAL_REVIEW = "NORMAL_REVIEW"

ROUTE_DESTINATIONS: dict[str, str] = {
    ROUTE_INPUT_REJECTED: NODE_ROUTE_INPUT_REJECTED,
    ROUTE_WORKFLOW_INCOMPLETE: NODE_ROUTE_WORKFLOW_INCOMPLETE,
    ROUTE_TAGGING_PATH: NODE_ROUTE_TAGGING,
    ROUTE_ESCALATION_PATH: NODE_ROUTE_ESCALATION,
    ROUTE_INVESTIGATION_PATH: NODE_ROUTE_INVESTIGATION,
    ROUTE_MULTI_FINDING_PATH: NODE_ROUTE_MULTI_FINDING,
    ROUTE_NORMAL_REVIEW_PATH: NODE_ROUTE_NORMAL_REVIEW,
}

ROUTE_NODE_SEQUENCE: tuple[str, ...] = tuple(ROUTE_DESTINATIONS.values())

# Follow-up condition for one decision action. This is a lookup only; it does
# not define a priority between actions.
ACTION_CONDITIONS: dict[str, str] = {
    "TAGGING_FIX": CONDITION_TAG_GAP,
    "BUDGET_ESCALATION": CONDITION_BUDGET_BREACH,
    "INVESTIGATE_SPIKE": CONDITION_LARGE_UNEXPLAINED,
    "OWNER_REVIEW": CONDITION_NORMAL_REVIEW,
    "NO_ACTION": CONDITION_NORMAL_REVIEW,
}

TraceStatus = Literal["COMPLETED", "SKIPPED", "FAILED"]


class GraphTraceEntry(TypedDict):
    """Simple trace of one graph node execution."""

    node: str
    status: TraceStatus
    summary: str
    entered_at: str
    completed_at: str
    duration_ms: float


class RouteSelection(TypedDict):
    """One deterministic route choice after the FinOps Decision Agent."""

    condition: str
    route: str
    destination: str
    reason: str


class RouteFollowUp(TypedDict):
    """Structured follow-up facts for one action or outcome."""

    action: str | None
    condition: str
    rules: list[str]
    facts: dict[str, Any]


class RouteContext(TypedDict):
    """Route-specific follow-ups prepared from existing deterministic outputs."""

    route: str
    condition: str
    follow_ups: list[RouteFollowUp]


class WorkflowState(TypedDict, total=False):
    """Typed graph state: the run-scoped shared workflow context for one run.

    The business fields mirror ``WorkflowContext``. ``agent_outputs``,
    ``errors`` and ``graph_trace`` use additive reducers so that a node update
    appends to the earlier values and never discards an earlier trace or error.
    ``graph_trace``, ``route_selection`` and ``route_context`` are internal
    graph bookkeeping and are not part of the API response.
    """

    workflow_id: str
    scenario_id: str | None
    status: Literal["PENDING", "COMPLETED", "INVALID_INPUT", "FAILED"]

    cost_event: CostEvent
    validated_event: CostEvent | None
    validation_result: ValidationOutput | None

    variance_metrics: VarianceOutput | None
    ownership_status: OwnershipOutput | None
    budget_flags: BudgetChangeOutput | None
    change_context: dict[str, Any]

    agent_outputs: Annotated[list[AgentTrace], operator.add]
    final_recommendation: DecisionOutput | None
    explanation: Explanation | None
    audit_reference: str | None
    errors: Annotated[list[str], operator.add]

    submitted_at: datetime
    completed_at: datetime | None

    route_selection: RouteSelection | None
    route_context: RouteContext | None
    graph_trace: Annotated[list[GraphTraceEntry], operator.add]


NodeResult = tuple[dict[str, Any], TraceStatus, str]


def _agent_trace(
    *,
    step: int,
    agent: str,
    status: Literal["COMPLETED", "SKIPPED", "FAILED"],
    summary: str,
    output: dict | None,
    started: float,
) -> AgentTrace:
    return AgentTrace(
        step=step,
        agent=agent,
        status=status,
        summary=summary,
        output=output,
        duration_ms=round((perf_counter() - started) * 1000, 3),
    )


def _summary_line(validation: ValidationOutput) -> str:
    if validation.is_valid:
        return (
            f"Input accepted for a {validation.period_days}-day cost period; "
            "all required fields passed validation."
        )
    return f"Input rejected with {len(validation.errors)} validation error(s)."


def _new_errors(existing: list[str], candidates: list[str]) -> list[str]:
    """Return candidates that are not already recorded, without duplicates."""
    seen = list(existing)
    added: list[str] = []
    for candidate in candidates:
        if candidate not in seen:
            seen.append(candidate)
            added.append(candidate)
    return added


def _runtime_config(
    config: RunnableConfig | None,
) -> tuple[FinOpsPolicy, WorkflowStore, AuditStore]:
    configurable = (config or {}).get("configurable", {})
    return (
        configurable.get("policy") or get_policy(),
        configurable.get("workflow_store") or WORKFLOW_STORE,
        configurable.get("audit_store") or AUDIT_STORE,
    )


def _llm_settings(config: RunnableConfig | None) -> LLMSettings:
    configurable = (config or {}).get("configurable", {})
    injected = configurable.get("llm_settings")
    return injected if isinstance(injected, LLMSettings) else load_llm_settings()


def _input_is_valid(state: WorkflowState) -> bool:
    return (
        state.get("validated_event") is not None
        and state.get("validation_result") is not None
    )


def context_from_state(state: WorkflowState) -> WorkflowContext:
    """Build the existing WorkflowContext model from graph state."""
    return WorkflowContext(
        workflow_id=state["workflow_id"],
        scenario_id=state.get("scenario_id"),
        status=state.get("status", "PENDING"),
        cost_event=state["cost_event"],
        validated_event=state.get("validated_event"),
        validation_result=state.get("validation_result"),
        variance_metrics=state.get("variance_metrics"),
        ownership_status=state.get("ownership_status"),
        budget_flags=state.get("budget_flags"),
        change_context=state.get("change_context", {}),
        agent_outputs=state.get("agent_outputs", []),
        final_recommendation=state.get("final_recommendation"),
        explanation=state.get("explanation"),
        audit_reference=state.get("audit_reference"),
        errors=state.get("errors", []),
        submitted_at=state["submitted_at"],
        completed_at=state.get("completed_at"),
    )


def build_initial_state(
    event: CostEvent, scenario_id: str | None = None
) -> WorkflowState:
    """Input for one graph run: the business input and empty trace lists."""
    return WorkflowState(
        cost_event=event,
        scenario_id=scenario_id,
        agent_outputs=[],
        errors=[],
        route_selection=None,
        route_context=None,
        graph_trace=[],
    )


# --- Nodes -----------------------------------------------------------------


def _context_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    context = build_context(state["cost_event"], scenario_id=state.get("scenario_id"))
    updates: dict[str, Any] = {
        "workflow_id": context.workflow_id,
        "scenario_id": context.scenario_id,
        "status": context.status,
        "cost_event": context.cost_event,
        "validated_event": None,
        "validation_result": None,
        "variance_metrics": None,
        "ownership_status": None,
        "budget_flags": None,
        "change_context": {},
        "final_recommendation": None,
        "explanation": None,
        "audit_reference": None,
        "route_context": None,
        "submitted_at": context.submitted_at,
        "completed_at": None,
    }
    return (
        updates,
        "COMPLETED",
        f"Initialised run-scoped workflow context {context.workflow_id}.",
    )


def _cost_intake_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    policy, _, _ = _runtime_config(config)
    event = state["cost_event"]
    started = perf_counter()
    try:
        validated_event, validation = run_cost_intake(event, policy)
        summary = _summary_line(validation)
        trace = _agent_trace(
            step=1,
            agent=INTAKE_AGENT,
            status="COMPLETED",
            summary=summary,
            output=validation.model_dump(mode="json"),
            started=started,
        )
        updates: dict[str, Any] = {
            "validated_event": validated_event,
            "validation_result": validation,
            "agent_outputs": [trace],
        }
        node_status: TraceStatus = "COMPLETED"
    except Exception as exc:  # pragma: no cover - defensive
        summary = f"Cost Intake Agent failed: {exc}"
        trace = _agent_trace(
            step=1,
            agent=INTAKE_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )
        updates = {
            "errors": [summary],
            "agent_outputs": [trace],
        }
        node_status = "FAILED"

    if updates.get("validated_event") is None or updates.get("validation_result") is None:
        updates["status"] = "INVALID_INPUT"
        validation = updates.get("validation_result")
        if validation is not None:
            extra = _new_errors(updates.get("errors", []), validation.errors)
            if extra:
                updates["errors"] = updates.get("errors", []) + extra
        return (
            updates,
            node_status,
            "Invalid input: analysis nodes will skip; decision, explanation and "
            "audit still run.",
        )

    return updates, node_status, summary


def _variance_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    if not _input_is_valid(state):
        return {}, "SKIPPED", "Skipped: no validated cost event."
    validated = state["validated_event"]
    assert validated is not None
    policy, _, _ = _runtime_config(config)
    started = perf_counter()
    try:
        variance = run_variance_analysis(validated, policy)
        summary = (
            f"{variance.direction} of {variance.percentage_variance:+.2f}% "
            f"({variance.absolute_variance:,.2f} {validated.currency}), "
            f"severity {variance.severity}."
        )
        trace = _agent_trace(
            step=2,
            agent=VARIANCE_AGENT,
            status="COMPLETED",
            summary=summary,
            output=variance.model_dump(mode="json"),
            started=started,
        )
        return {"variance_metrics": variance, "agent_outputs": [trace]}, "COMPLETED", summary
    except Exception as exc:  # pragma: no cover - defensive
        error = f"Variance Agent failed: {exc}"
        trace = _agent_trace(
            step=2,
            agent=VARIANCE_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )
        return {"errors": [error], "agent_outputs": [trace]}, "FAILED", error


def _ownership_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    if not _input_is_valid(state):
        return {}, "SKIPPED", "Skipped: no validated cost event."
    validated = state["validated_event"]
    assert validated is not None
    policy, _, _ = _runtime_config(config)
    started = perf_counter()
    try:
        ownership = run_ownership_check(validated, policy)
        summary = (
            "Ownership and tags complete."
            if ownership.is_compliant
            else "Missing metadata: "
            + (", ".join(ownership.missing_metadata) or "none")
        )
        trace = _agent_trace(
            step=3,
            agent=OWNERSHIP_AGENT,
            status="COMPLETED",
            summary=summary,
            output=ownership.model_dump(mode="json"),
            started=started,
        )
        return (
            {"ownership_status": ownership, "agent_outputs": [trace]},
            "COMPLETED",
            summary,
        )
    except Exception as exc:  # pragma: no cover - defensive
        error = f"Ownership & Tagging Agent failed: {exc}"
        trace = _agent_trace(
            step=3,
            agent=OWNERSHIP_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )
        return {"errors": [error], "agent_outputs": [trace]}, "FAILED", error


def _budget_change_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    if not _input_is_valid(state):
        return {}, "SKIPPED", "Skipped: no validated cost event."
    validated = state["validated_event"]
    assert validated is not None
    policy, _, _ = _runtime_config(config)
    started = perf_counter()
    budget: BudgetChangeOutput | None = None
    try:
        budget = run_budget_change_check(validated, policy)
        change_context = build_change_context(validated, budget)
        summary = (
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
        )
        trace = _agent_trace(
            step=4,
            agent=BUDGET_AGENT,
            status="COMPLETED",
            summary=summary,
            output=budget.model_dump(mode="json"),
            started=started,
        )
        updates: dict[str, Any] = {
            "budget_flags": budget,
            "change_context": change_context,
            "agent_outputs": [trace],
        }
        node_status: TraceStatus = "COMPLETED"
    except Exception as exc:  # pragma: no cover - defensive
        error = f"Budget & Change Agent failed: {exc}"
        trace = _agent_trace(
            step=4,
            agent=BUDGET_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )
        updates = {"errors": [error], "agent_outputs": [trace]}
        if budget is not None:
            updates["budget_flags"] = budget
        summary = error
        node_status = "FAILED"

    # Final workflow status after the last domain node (Phase 1 semantics).
    variance = updates.get("variance_metrics", state.get("variance_metrics"))
    ownership = updates.get("ownership_status", state.get("ownership_status"))
    budget_flags = updates.get("budget_flags", state.get("budget_flags"))
    if any(value is None for value in (variance, ownership, budget_flags)):
        updates["status"] = "FAILED"
    else:
        updates["status"] = "COMPLETED"

    return updates, node_status, summary


def _finops_decision_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    policy, _, _ = _runtime_config(config)
    context = context_from_state(state)
    step = len(state.get("agent_outputs", [])) + 1
    started = perf_counter()
    try:
        decision = run_finops_decision(context, policy)
        summary = (
            "Recommendation: " + ", ".join(decision.actions)
            if decision.actions
            else f"No recommendation ({decision.decision_status})."
        )
        trace = _agent_trace(
            step=step,
            agent=DECISION_AGENT,
            status="COMPLETED",
            summary=summary,
            output=decision.model_dump(mode="json"),
            started=started,
        )
        updates: dict[str, Any] = {
            "final_recommendation": decision,
            "agent_outputs": [trace],
        }
        extra_errors = _new_errors(
            list(state.get("errors", [])),
            [
                reason
                for reason in decision.reasons
                if decision.decision_status != "RECOMMENDED"
            ],
        )
        if extra_errors:
            updates["errors"] = extra_errors
        return updates, "COMPLETED", summary
    except Exception as exc:  # pragma: no cover - defensive
        error = f"FinOps Decision Agent failed: {exc}"
        trace = _agent_trace(
            step=step,
            agent=DECISION_AGENT,
            status="FAILED",
            summary=str(exc),
            output=None,
            started=started,
        )
        # No decision output exists, so this is an agent failure. Match the
        # domain failure convention: status FAILED maps to audit fallback
        # AGENT_FAILURE, and the workflow_incomplete route still runs.
        return (
            {"errors": [error], "agent_outputs": [trace], "status": "FAILED"},
            "FAILED",
            error,
        )


def _explanation_audit_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    policy, workflow_store, audit_store = _runtime_config(config)
    context = context_from_state(state)
    context.explanation = state.get("explanation") or build_explanation(context)
    context.completed_at = datetime.now(timezone.utc)
    record = record_audit(
        context,
        policy,
        audit_store,
        route_selection=state.get("route_selection"),
    )
    context.audit_reference = record.audit_id
    workflow_store.save(context)
    summary = (
        f"Explanation built; audit record {record.audit_id} stored; "
        f"workflow {context.workflow_id} saved with status {context.status}."
    )
    updates: dict[str, Any] = {
        "explanation": context.explanation,
        "completed_at": context.completed_at,
        "audit_reference": context.audit_reference,
    }
    return updates, "COMPLETED", summary


# --- Controlled LLM explanation enhancement (Phase 2.3) --------------------


def _build_llm_evidence(state: WorkflowState, explanation: Explanation) -> dict[str, Any]:
    """Bounded evidence from deterministic outputs only; never the full state."""
    decision = state.get("final_recommendation")
    selection = state.get("route_selection")
    validation = state.get("validation_result")
    variance = state.get("variance_metrics")
    ownership = state.get("ownership_status")
    budget = state.get("budget_flags")
    route_context = state.get("route_context")
    event = state["cost_event"]

    route = None
    if selection is not None:
        route = {
            "condition": selection["condition"],
            "route": selection["route"],
            "reason": selection["reason"],
        }

    decision_payload = None
    if decision is not None:
        decision_payload = {
            "decision_status": decision.decision_status,
            "actions": list(decision.actions),
            "triggered_rules": list(decision.triggered_rules),
            "priority": decision.priority,
            "score": decision.score,
            "guardrails": list(decision.guardrails),
            "triggered_rule_details": [
                {
                    "rule_id": evaluation.rule_id,
                    "action": evaluation.action,
                    "description": evaluation.description,
                    "reason": evaluation.reason,
                }
                for evaluation in decision.rule_evaluations
                if evaluation.triggered
            ],
            "evidence": [
                {
                    "source_agent": item.source_agent,
                    "metric": item.metric,
                    "value": item.value,
                    "detail": item.detail,
                }
                for item in decision.evidence
            ],
        }

    findings = {
        "validation": (
            None
            if validation is None
            else {
                "is_valid": validation.is_valid,
                "errors": list(validation.errors),
                "warnings": list(validation.warnings),
            }
        ),
        "variance": (
            None
            if variance is None
            else {
                "baseline_cost": variance.baseline_cost,
                "current_cost": variance.current_cost,
                "absolute_variance": variance.absolute_variance,
                "percentage_variance": variance.percentage_variance,
                "direction": variance.direction,
                "severity": variance.severity,
            }
        ),
        "ownership": (
            None
            if ownership is None
            else {
                "owner": ownership.owner,
                "owner_found": ownership.owner_found,
                "required_tags": list(ownership.required_tags),
                "missing_tags": list(ownership.missing_tags),
                "missing_metadata": list(ownership.missing_metadata),
                "is_compliant": ownership.is_compliant,
            }
        ),
        "budget": (
            None
            if budget is None
            else {
                "budget_threshold": budget.budget_threshold,
                "current_cost": budget.current_cost,
                "budget_breached": budget.budget_breached,
                "budget_excess": budget.budget_excess,
                "budget_utilisation_percent": budget.budget_utilisation_percent,
                "planned_change": budget.planned_change,
                "change_reference": budget.change_reference,
                "change_status": budget.change_status,
            }
        ),
    }

    follow_ups = []
    if route_context is not None:
        follow_ups = [
            {
                "action": follow_up["action"],
                "condition": follow_up["condition"],
                "rules": list(follow_up["rules"]),
                "facts": follow_up["facts"],
            }
            for follow_up in route_context["follow_ups"]
        ]

    return {
        "resource": {
            "resource_id": event.resource_id,
            "resource_name": event.resource_name,
            "resource_type": event.resource_type,
            "currency": event.currency,
        },
        "route": route,
        "decision": decision_payload,
        "findings": findings,
        "follow_ups": follow_ups,
        "limitations": list(explanation.limitations),
        "errors": list(state.get("errors", [])),
    }


def _llm_is_applicable(state: WorkflowState) -> bool:
    """Return False when there is no valid recommendation to explain."""
    selection = state.get("route_selection")
    if selection is not None and selection["condition"] in (
        CONDITION_INPUT_REJECTED,
        CONDITION_WORKFLOW_INCOMPLETE,
    ):
        return False
    decision = state.get("final_recommendation")
    if decision is None:
        return False
    if decision.decision_status in ("INVALID_INPUT", "INCOMPLETE", "FAILED"):
        return False
    if decision.decision_status != "RECOMMENDED":
        return False
    if not decision.actions:
        return False
    return True


def _llm_explanation_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    """Add validated LLM enhancement text to the deterministic explanation.

    The deterministic explanation is always built first and always kept. The
    LLM result only fills the additive ``explanation.llm`` field. Rejected
    input and incomplete workflows skip the provider call (SKIPPED). Any LLM
    error or unexpected failure becomes fallback metadata and never fails the
    workflow.
    """
    settings = _llm_settings(config)
    context = context_from_state(state)
    explanation = build_explanation(context)
    if not _llm_is_applicable(state):
        enhancement = skipped_llm_enhancement(settings)
    else:
        try:
            evidence = _build_llm_evidence(state, explanation)
            enhancement = enhance_explanation(evidence, settings=settings)
        except Exception as exc:  # pragma: no cover - defensive fallback
            logger.error(
                "workflow_graph llm_explanation_fallback workflow_id=%s "
                "error_type=%s",
                state.get("workflow_id"),
                type(exc).__name__,
            )
            enhancement = fallback_llm_enhancement(settings)
    explanation = explanation.model_copy(update={"llm": enhancement})
    summary = (
        f"LLM explanation status {enhancement.status} "
        f"(provider {enhancement.provider}, model {enhancement.model}); "
        f"fallback_used={enhancement.fallback_used}, "
        f"validation_status={enhancement.validation_status}, "
        f"duration_ms={enhancement.duration_ms}."
    )
    return {"explanation": explanation}, "COMPLETED", summary


# --- Deterministic routing (Phase 2.2) -------------------------------------


def _unique_actions(actions: list[str]) -> list[str]:
    """Return distinct actions in the existing decision reporting order."""
    unique: list[str] = []
    for action in actions:
        if action not in unique:
            unique.append(action)
    return unique


def _missing_outputs(state: WorkflowState) -> list[str]:
    return [
        name
        for name in (
            "validated_event",
            "variance_metrics",
            "ownership_status",
            "budget_flags",
        )
        if state.get(name) is None
    ]


def evaluate_route(state: WorkflowState) -> RouteSelection:
    """Deterministic routing test on the completed decision output.

    Pure function: it reads the existing decision status, decision action set
    and domain agent outputs, and returns the condition, route, destination
    node and a short reason. It never changes the decision, never invents a
    priority between actions and never suppresses a finding.
    """
    decision = state.get("final_recommendation")

    if decision is None:
        return RouteSelection(
            condition=CONDITION_WORKFLOW_INCOMPLETE,
            route=ROUTE_WORKFLOW_INCOMPLETE,
            destination=NODE_ROUTE_WORKFLOW_INCOMPLETE,
            reason=(
                "FinOps Decision Agent produced no output, so the workflow "
                "is incomplete."
            ),
        )

    if decision.decision_status == "INVALID_INPUT":
        validation = state.get("validation_result")
        error_count = (
            len(validation.errors) if validation is not None else len(decision.reasons)
        )
        return RouteSelection(
            condition=CONDITION_INPUT_REJECTED,
            route=ROUTE_INPUT_REJECTED,
            destination=NODE_ROUTE_INPUT_REJECTED,
            reason=(
                f"Decision status is INVALID_INPUT after {error_count} validation "
                "error(s); no review route applies."
            ),
        )

    if decision.decision_status == "INCOMPLETE":
        missing = _missing_outputs(state)
        detail = (
            "missing output(s): " + ", ".join(missing)
            if missing
            else "an agent output is missing"
        )
        return RouteSelection(
            condition=CONDITION_WORKFLOW_INCOMPLETE,
            route=ROUTE_WORKFLOW_INCOMPLETE,
            destination=NODE_ROUTE_WORKFLOW_INCOMPLETE,
            reason=(
                f"Decision status is INCOMPLETE ({detail}); no recommendation "
                "route applies."
            ),
        )

    actions = _unique_actions(list(decision.actions))

    if len(actions) >= 2:
        return RouteSelection(
            condition=CONDITION_MULTI_FINDING,
            route=ROUTE_MULTI_FINDING_PATH,
            destination=NODE_ROUTE_MULTI_FINDING,
            reason=(
                "Decision actions apply together without a route priority: "
                + ", ".join(actions)
                + f". All {len(actions)} follow-ups are prepared."
            ),
        )

    if actions == ["TAGGING_FIX"]:
        ownership = state.get("ownership_status")
        gaps = (
            ", ".join(ownership.missing_metadata)
            if ownership is not None and ownership.missing_metadata
            else "owner or tag metadata"
        )
        return RouteSelection(
            condition=CONDITION_TAG_GAP,
            route=ROUTE_TAGGING_PATH,
            destination=NODE_ROUTE_TAGGING,
            reason=f"Decision action TAGGING_FIX applies: missing {gaps}.",
        )

    if actions == ["BUDGET_ESCALATION"]:
        budget = state.get("budget_flags")
        currency = state["cost_event"].currency
        detail = (
            f"spend {budget.current_cost:,.2f} {currency} exceeds the budget of "
            f"{budget.budget_threshold:,.2f} {currency} by "
            f"{budget.budget_excess:,.2f} {currency} "
            f"({budget.budget_utilisation_percent:.2f}% of budget)"
            if budget is not None
            else "budget threshold breach"
        )
        return RouteSelection(
            condition=CONDITION_BUDGET_BREACH,
            route=ROUTE_ESCALATION_PATH,
            destination=NODE_ROUTE_ESCALATION,
            reason=f"Decision action BUDGET_ESCALATION applies: {detail}.",
        )

    if actions == ["INVESTIGATE_SPIKE"]:
        variance = state.get("variance_metrics")
        currency = state["cost_event"].currency
        detail = (
            f"cost increased {variance.percentage_variance:+.2f}% "
            f"({variance.absolute_variance:,.2f} {currency}) with severity "
            f"{variance.severity} and no approved planned change"
            if variance is not None
            else "large unexplained variance"
        )
        return RouteSelection(
            condition=CONDITION_LARGE_UNEXPLAINED,
            route=ROUTE_INVESTIGATION_PATH,
            destination=NODE_ROUTE_INVESTIGATION,
            reason=f"Decision action INVESTIGATE_SPIKE applies: {detail}.",
        )

    # Normal review path: OWNER_REVIEW (approved planned change or moderate
    # unexplained variance) or NO_ACTION.
    budget = state.get("budget_flags")
    if "OWNER_REVIEW" in actions and budget is not None and budget.planned_change:
        reason = (
            "Decision action OWNER_REVIEW applies; an approved planned change is "
            f"recorded ({budget.change_reference or 'no reference'})."
        )
    elif "OWNER_REVIEW" in actions:
        reason = (
            "Decision action OWNER_REVIEW applies for a moderate variance without "
            "an approved planned change."
        )
    else:
        reason = (
            "No tag gap, budget breach, large unexplained variance or owner "
            f"review applies; decision actions: {', '.join(actions) or 'none'}."
        )
    return RouteSelection(
        condition=CONDITION_NORMAL_REVIEW,
        route=ROUTE_NORMAL_REVIEW_PATH,
        destination=NODE_ROUTE_NORMAL_REVIEW,
        reason=reason,
    )


def route_after_decision(state: WorkflowState) -> str:
    """LangGraph conditional-edge router: select from the decision action set."""
    selection = evaluate_route(state)
    workflow_id = state.get("workflow_id")
    logger.info(
        "workflow_graph route_evaluated workflow_id=%s route=%s condition=%s",
        workflow_id,
        selection["route"],
        selection["condition"],
    )
    logger.info(
        "workflow_graph route_selected workflow_id=%s route=%s destination=%s reason=%s",
        workflow_id,
        selection["route"],
        selection["destination"],
        selection["reason"],
    )
    return selection["destination"]


# --- Route context builders ------------------------------------------------


def _action_rules(decision: DecisionOutput, action: str) -> list[str]:
    """Return triggered rule IDs for one action from the decision output."""
    return [
        evaluation.rule_id
        for evaluation in decision.rule_evaluations
        if evaluation.triggered and evaluation.action == action
    ]


def _tagging_facts(state: WorkflowState) -> dict[str, Any]:
    ownership = state.get("ownership_status")
    if ownership is None:
        return {}
    return {
        "owner": ownership.owner,
        "owner_found": ownership.owner_found,
        "missing_metadata": list(ownership.missing_metadata),
        "missing_tags": list(ownership.missing_tags),
    }


def _budget_facts(state: WorkflowState) -> dict[str, Any]:
    budget = state.get("budget_flags")
    if budget is None:
        return {}
    return {
        "currency": state["cost_event"].currency,
        "budget_threshold": budget.budget_threshold,
        "current_cost": budget.current_cost,
        "budget_excess": budget.budget_excess,
        "budget_utilisation_percent": budget.budget_utilisation_percent,
        "budget_breached": budget.budget_breached,
    }


def _variance_facts(state: WorkflowState) -> dict[str, Any]:
    variance = state.get("variance_metrics")
    if variance is None:
        return {}
    return {
        "currency": state["cost_event"].currency,
        "baseline_cost": variance.baseline_cost,
        "current_cost": variance.current_cost,
        "absolute_variance": variance.absolute_variance,
        "percentage_variance": variance.percentage_variance,
        "direction": variance.direction,
        "severity": variance.severity,
    }


def _owner_review_facts(state: WorkflowState) -> dict[str, Any]:
    budget = state.get("budget_flags")
    variance = state.get("variance_metrics")
    return {
        "currency": state["cost_event"].currency,
        "planned_change": budget.planned_change if budget is not None else None,
        "change_reference": budget.change_reference if budget is not None else None,
        "change_status": budget.change_status if budget is not None else None,
        "percentage_variance": (
            variance.percentage_variance if variance is not None else None
        ),
        "direction": variance.direction if variance is not None else None,
        "severity": variance.severity if variance is not None else None,
    }


def _build_follow_up(
    action: str, state: WorkflowState, decision: DecisionOutput
) -> RouteFollowUp:
    """Build one structured follow-up from existing deterministic outputs."""
    if action == "TAGGING_FIX":
        facts = _tagging_facts(state)
    elif action == "BUDGET_ESCALATION":
        facts = _budget_facts(state)
    elif action == "INVESTIGATE_SPIKE":
        facts = _variance_facts(state)
    elif action == "OWNER_REVIEW":
        facts = _owner_review_facts(state)
    elif action == "NO_ACTION":
        facts = {"decision_status": decision.decision_status}
    else:  # pragma: no cover - ActionType restricts the valid actions
        facts = {}
    return RouteFollowUp(
        action=action,
        condition=ACTION_CONDITIONS.get(action, CONDITION_NORMAL_REVIEW),
        rules=_action_rules(decision, action),
        facts=facts,
    )


def _single_follow_up_context(
    state: WorkflowState, selection: RouteSelection, action: str
) -> RouteContext:
    decision = state.get("final_recommendation")
    assert decision is not None
    return RouteContext(
        route=selection["route"],
        condition=selection["condition"],
        follow_ups=[_build_follow_up(action, state, decision)],
    )


def _multi_finding_context(
    state: WorkflowState, selection: RouteSelection
) -> RouteContext:
    decision = state.get("final_recommendation")
    assert decision is not None
    actions = _unique_actions(list(decision.actions))
    return RouteContext(
        route=selection["route"],
        condition=selection["condition"],
        follow_ups=[_build_follow_up(action, state, decision) for action in actions],
    )


def _input_rejected_context(
    state: WorkflowState, selection: RouteSelection
) -> RouteContext:
    decision = state.get("final_recommendation")
    assert decision is not None
    validation = state.get("validation_result")
    if validation is not None and validation.errors:
        errors = list(validation.errors)
    else:
        errors = list(decision.reasons)
    return RouteContext(
        route=selection["route"],
        condition=selection["condition"],
        follow_ups=[
            RouteFollowUp(
                action=None,
                condition=CONDITION_INPUT_REJECTED,
                rules=list(decision.triggered_rules),
                facts={
                    "decision_status": decision.decision_status,
                    "error_count": len(errors),
                    "validation_errors": errors,
                },
            )
        ],
    )


def _workflow_incomplete_context(
    state: WorkflowState, selection: RouteSelection
) -> RouteContext:
    decision = state.get("final_recommendation")
    return RouteContext(
        route=selection["route"],
        condition=selection["condition"],
        follow_ups=[
            RouteFollowUp(
                action=None,
                condition=CONDITION_WORKFLOW_INCOMPLETE,
                rules=list(decision.triggered_rules) if decision is not None else [],
                facts={
                    "decision_available": decision is not None,
                    "decision_status": (
                        decision.decision_status if decision is not None else None
                    ),
                    "missing_outputs": _missing_outputs(state),
                    "agent_errors": list(state.get("errors", [])),
                },
            )
        ],
    )


def _normal_review_context(
    state: WorkflowState, selection: RouteSelection
) -> RouteContext:
    decision = state.get("final_recommendation")
    assert decision is not None
    actions = _unique_actions(list(decision.actions))
    if actions:
        follow_ups = [_build_follow_up(action, state, decision) for action in actions]
    else:  # pragma: no cover - defensive
        follow_ups = [
            RouteFollowUp(
                action=None,
                condition=CONDITION_NORMAL_REVIEW,
                rules=list(decision.triggered_rules),
                facts={"decision_status": decision.decision_status},
            )
        ]
    return RouteContext(
        route=selection["route"],
        condition=selection["condition"],
        follow_ups=follow_ups,
    )


def _finish_route(
    state: WorkflowState, selection: RouteSelection, route_context: RouteContext
) -> NodeResult:
    labels = [
        follow_up["action"] or follow_up["condition"]
        for follow_up in route_context["follow_ups"]
    ]
    logger.info(
        "workflow_graph route_context_prepared workflow_id=%s route=%s follow_ups=%s",
        state.get("workflow_id"),
        selection["route"],
        ",".join(labels),
    )
    summary = (
        f"Route {selection['route']} selected for condition "
        f"{selection['condition']}: {selection['reason']} "
        f"Prepared {len(labels)} follow-up(s): {', '.join(labels) or 'none'}."
    )
    return (
        {"route_selection": selection, "route_context": route_context},
        "COMPLETED",
        summary,
    )


# --- Distinct route handlers -----------------------------------------------


def _route_input_rejected_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(state, selection, _input_rejected_context(state, selection))


def _route_workflow_incomplete_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state, selection, _workflow_incomplete_context(state, selection)
    )


def _route_tagging_node(state: WorkflowState, config: RunnableConfig) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state,
        selection,
        _single_follow_up_context(state, selection, "TAGGING_FIX"),
    )


def _route_escalation_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state,
        selection,
        _single_follow_up_context(state, selection, "BUDGET_ESCALATION"),
    )


def _route_investigation_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state,
        selection,
        _single_follow_up_context(state, selection, "INVESTIGATE_SPIKE"),
    )


def _route_multi_finding_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state, selection, _multi_finding_context(state, selection)
    )


def _route_normal_review_node(
    state: WorkflowState, config: RunnableConfig
) -> NodeResult:
    selection = evaluate_route(state)
    return _finish_route(
        state, selection, _normal_review_context(state, selection)
    )


ROUTE_NODE_HANDLERS = {
    NODE_ROUTE_INPUT_REJECTED: _route_input_rejected_node,
    NODE_ROUTE_WORKFLOW_INCOMPLETE: _route_workflow_incomplete_node,
    NODE_ROUTE_TAGGING: _route_tagging_node,
    NODE_ROUTE_ESCALATION: _route_escalation_node,
    NODE_ROUTE_INVESTIGATION: _route_investigation_node,
    NODE_ROUTE_MULTI_FINDING: _route_multi_finding_node,
    NODE_ROUTE_NORMAL_REVIEW: _route_normal_review_node,
}


# --- Graph -----------------------------------------------------------------


def _traced(node_id: str, node_fn):
    """Wrap a node to log entry/exit and append one graph trace entry."""

    def node(state: WorkflowState, config: RunnableConfig) -> dict[str, Any]:
        started = perf_counter()
        entered_at = datetime.now(timezone.utc)
        workflow_id = state.get("workflow_id")
        logger.info(
            "workflow_graph node_enter node=%s workflow_id=%s", node_id, workflow_id
        )
        try:
            updates, status, summary = node_fn(state, config)
        except Exception:
            logger.exception(
                "workflow_graph node_raise node=%s workflow_id=%s", node_id, workflow_id
            )
            raise
        entry: GraphTraceEntry = {
            "node": node_id,
            "status": status,
            "summary": summary,
            "entered_at": entered_at.isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "duration_ms": round((perf_counter() - started) * 1000, 3),
        }
        logger.info(
            "workflow_graph node_exit node=%s workflow_id=%s status=%s duration_ms=%s",
            node_id,
            workflow_id,
            status,
            entry["duration_ms"],
        )
        return {**updates, "graph_trace": [entry]}

    return node


def build_workflow_graph() -> CompiledStateGraph:
    """Build and compile the AA014 workflow graph with deterministic routes."""
    graph = StateGraph(WorkflowState)
    graph.add_node(NODE_CONTEXT, _traced(NODE_CONTEXT, _context_node))
    graph.add_node(NODE_COST_INTAKE, _traced(NODE_COST_INTAKE, _cost_intake_node))
    graph.add_node(NODE_VARIANCE, _traced(NODE_VARIANCE, _variance_node))
    graph.add_node(NODE_OWNERSHIP, _traced(NODE_OWNERSHIP, _ownership_node))
    graph.add_node(NODE_BUDGET_CHANGE, _traced(NODE_BUDGET_CHANGE, _budget_change_node))
    graph.add_node(
        NODE_FINOPS_DECISION, _traced(NODE_FINOPS_DECISION, _finops_decision_node)
    )
    for route_node, handler in ROUTE_NODE_HANDLERS.items():
        graph.add_node(route_node, _traced(route_node, handler))
        graph.add_edge(route_node, NODE_LLM_EXPLANATION)
    graph.add_node(
        NODE_LLM_EXPLANATION, _traced(NODE_LLM_EXPLANATION, _llm_explanation_node)
    )
    graph.add_node(
        NODE_EXPLANATION_AUDIT, _traced(NODE_EXPLANATION_AUDIT, _explanation_audit_node)
    )

    graph.add_edge(START, NODE_CONTEXT)
    graph.add_edge(NODE_CONTEXT, NODE_COST_INTAKE)
    graph.add_edge(NODE_COST_INTAKE, NODE_VARIANCE)
    graph.add_edge(NODE_VARIANCE, NODE_OWNERSHIP)
    graph.add_edge(NODE_OWNERSHIP, NODE_BUDGET_CHANGE)
    graph.add_edge(NODE_BUDGET_CHANGE, NODE_FINOPS_DECISION)
    graph.add_conditional_edges(
        NODE_FINOPS_DECISION,
        route_after_decision,
        {route_node: route_node for route_node in ROUTE_DESTINATIONS.values()},
    )
    graph.add_edge(NODE_LLM_EXPLANATION, NODE_EXPLANATION_AUDIT)
    graph.add_edge(NODE_EXPLANATION_AUDIT, END)

    return graph.compile()


WORKFLOW_GRAPH = build_workflow_graph()


def run_workflow_graph(
    event: CostEvent,
    *,
    policy: FinOpsPolicy | None = None,
    scenario_id: str | None = None,
    workflow_store: WorkflowStore | None = None,
    audit_store: AuditStore | None = None,
    llm_settings: LLMSettings | None = None,
) -> WorkflowState:
    """Invoke the compiled graph once and return the final graph state."""
    state = build_initial_state(event, scenario_id=scenario_id)
    config: RunnableConfig = {
        "configurable": {
            "policy": policy or get_policy(),
            "workflow_store": workflow_store or WORKFLOW_STORE,
            "audit_store": audit_store or AUDIT_STORE,
            "llm_settings": llm_settings,
        }
    }
    final_state = WORKFLOW_GRAPH.invoke(state, config=config)
    return final_state  # type: ignore[return-value]
