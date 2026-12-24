"""Audit record builder for AA014."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import datetime, timezone

from app.config import FinOpsPolicy, get_policy
from app.models.audit import AuditRecord, AuditRoute
from app.models.llm import LLMExecutionMetadata
from app.models.workflow_context import WorkflowContext
from app.services.stores import AUDIT_STORE, AuditStore


def _input_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _audit_route(route_selection: Mapping[str, str] | None) -> AuditRoute | None:
    if route_selection is None:
        return None
    return AuditRoute(
        condition=route_selection["condition"],
        route=route_selection["route"],
        destination=route_selection["destination"],
        reason=route_selection["reason"],
    )


def _audit_llm(context: WorkflowContext) -> LLMExecutionMetadata | None:
    """Safe LLM metadata only; never prompts, keys, headers or raw responses."""
    if context.explanation is None or context.explanation.llm is None:
        return None
    return LLMExecutionMetadata.model_validate(
        context.explanation.llm.model_dump(exclude={"content"})
    )


def build_audit_record(
    context: WorkflowContext,
    policy: FinOpsPolicy | None = None,
    route_selection: Mapping[str, str] | None = None,
) -> AuditRecord:
    """Create the audit record for a completed workflow.

    ``route_selection`` is optional so existing callers keep the same behavior.
    When given, it is recorded in the additive ``route`` field only.
    """
    policy = policy or get_policy()
    input_payload = context.cost_event.model_dump(mode="json")
    decision = context.final_recommendation

    agent_outputs = {
        trace.agent: {
            "step": trace.step,
            "status": trace.status,
            "summary": trace.summary,
            "output": trace.output,
            "duration_ms": trace.duration_ms,
        }
        for trace in context.agent_outputs
    }

    fallback_status = "NONE"
    if context.status == "FAILED":
        fallback_status = "AGENT_FAILURE"
    elif context.status == "INVALID_INPUT":
        fallback_status = "INPUT_REJECTED"

    return AuditRecord(
        audit_id=f"AUD-{context.workflow_id}",
        workflow_id=context.workflow_id,
        scenario_id=context.scenario_id,
        executed_at=datetime.now(timezone.utc),
        input_reference={"cost_event": input_payload},
        input_hash=_input_hash(input_payload),
        policy=policy.as_report(),
        agent_sequence=context.agent_sequence,
        agent_outputs=agent_outputs,
        triggered_rules=decision.triggered_rules if decision else [],
        final_actions=decision.actions if decision else [],
        explanation_summary=(
            context.explanation.headline if context.explanation else ""
        ),
        errors=list(context.errors),
        fallback_status=fallback_status,
        status=context.status,
        route=_audit_route(route_selection),
        llm=_audit_llm(context),
    )


def record_audit(
    context: WorkflowContext,
    policy: FinOpsPolicy | None = None,
    store: AuditStore | None = None,
    *,
    route_selection: Mapping[str, str] | None = None,
) -> AuditRecord:
    """Build and store the audit record, then return it."""
    record = build_audit_record(context, policy, route_selection=route_selection)
    (store or AUDIT_STORE).add(record)
    return record
