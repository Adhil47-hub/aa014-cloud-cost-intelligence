"""Explanation builder.

The explanation is derived from the workflow state only: validation result,
agent outputs and triggered rules.  It never adds evidence that the agents
did not produce.
"""

from __future__ import annotations

from app.models.agent_outputs import ACTION_ORDER
from app.models.explanation import Explanation
from app.models.workflow_context import WorkflowContext


def build_explanation(context: WorkflowContext) -> Explanation:
    decision = context.final_recommendation
    if decision is None:
        return Explanation(
            headline="No recommendation is available for this workflow.",
            narrative=["The FinOps Decision Agent did not produce an output."],
            limitations=["Workflow state is incomplete."],
        )

    guardrails = list(decision.guardrails)
    limitations: list[str] = []

    if decision.decision_status != "RECOMMENDED":
        if decision.decision_status == "INVALID_INPUT":
            headline = (
                "Input rejected by the Cost Intake Agent. "
                "No review recommendation was produced."
            )
            narrative = [
                "The submitted cost event did not pass validation, so the domain "
                "agents were not executed.",
                "Invalid input: " + "; ".join(decision.reasons),
            ]
        else:
            headline = (
                "Workflow incomplete. No review recommendation was produced."
            )
            narrative = [
                "One or more domain agents did not return an output. The decision "
                "engine does not produce a recommendation from an incomplete "
                "workflow."
            ] + decision.reasons
        limitations.extend(context.errors)
        return Explanation(
            headline=headline,
            narrative=narrative,
            rule_reasons=decision.reasons,
            evidence=decision.evidence,
            limitations=limitations,
            guardrails=guardrails,
        )

    actions = [action for action in ACTION_ORDER if action in decision.actions]
    action_text = ", ".join(actions)
    headline = (
        f"{len(actions)} recommendation{'s' if len(actions) != 1 else ''} "
        f"for {context.cost_event.resource_id}: {action_text}."
    )

    narrative: list[str] = []
    executed = ", ".join(context.agent_sequence)
    if executed:
        narrative.append(f"Agents executed: {executed}.")

    validation = context.validation_result
    if validation is not None:
        narrative.append(
            f"Cost Intake Agent accepted the event for a "
            f"{validation.period_days}-day period."
            if validation.is_valid
            else "Cost Intake Agent rejected the event."
        )
        limitations.extend(validation.warnings)

    variance = context.variance_metrics
    if variance is not None:
        narrative.append(
            "Variance Agent measured a "
            f"{variance.direction.lower()} of {variance.absolute_variance:,.2f} "
            f"{context.cost_event.currency} ({variance.percentage_variance:+.2f}%), "
            f"severity {variance.severity}."
        )

    ownership = context.ownership_status
    if ownership is not None:
        if ownership.is_compliant:
            narrative.append(
                "Ownership & Tagging Agent found an owner and all required tags."
            )
        else:
            gaps = ", ".join(ownership.missing_metadata) or "unknown"
            narrative.append(
                f"Ownership & Tagging Agent found allocation gaps: {gaps}."
            )

    budget = context.budget_flags
    if budget is not None:
        budget_statement = (
            f"Budget & Change Agent measured {budget.budget_utilisation_percent:.2f}% "
            f"budget utilisation ({budget.budget_excess:,.2f} "
            f"{context.cost_event.currency} above threshold)"
            if budget.budget_breached
            else "Budget & Change Agent found spend within the budget threshold"
        )
        change_statement = (
            f"an approved planned change is recorded "
            f"({budget.change_reference or 'no reference'})"
            if budget.planned_change
            else "no approved planned change is recorded"
        )
        narrative.append(f"{budget_statement}; {change_statement}.")

    if decision.triggered_rules:
        narrative.append(
            "Triggered rules: " + ", ".join(decision.triggered_rules) + "."
        )
    narrative.append(
        "FinOps Decision Agent evaluated every rule independently and kept all "
        f"applicable actions: {action_text}."
    )

    # Grounded limitations only.
    if variance is not None and variance.direction == "DECREASE":
        limitations.append(
            "Cost decreased for this period; a decrease is not treated as a "
            "spike by the configured rules."
        )
    if budget is not None and budget.planned_change and not budget.change_reference:
        limitations.append(
            "The planned change has no change_reference, so its approval cannot "
            "be evidenced from this input."
        )
    if context.errors:
        limitations.extend(context.errors)
    limitations.append(
        "Severity bands are configuration values, not financial forecasts."
    )

    return Explanation(
        headline=headline,
        narrative=narrative,
        rule_reasons=decision.reasons,
        evidence=decision.evidence,
        limitations=limitations,
        guardrails=guardrails,
    )
