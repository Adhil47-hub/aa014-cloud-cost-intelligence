"""Evidence helpers shared by the decision engine and the explanation builder.

Evidence is read from agent outputs only. Nothing is invented: a metric is
reported only when the agent that owns it produced a value.
"""

from __future__ import annotations

from app.models.agent_outputs import EvidenceItem
from app.models.workflow_context import WorkflowContext


def _money(value: float, currency: str) -> str:
    return f"{value:,.2f} {currency}"


def collect_evidence(context: WorkflowContext) -> list[EvidenceItem]:
    """Return ordered evidence items grounded in the workflow state."""
    currency = context.cost_event.currency
    evidence: list[EvidenceItem] = []

    variance = context.variance_metrics
    if variance is not None:
        evidence.append(
            EvidenceItem(
                source_agent="Variance Agent",
                metric="Baseline cost",
                value=_money(variance.baseline_cost, currency),
                detail="Historical baseline supplied with the cost event.",
            )
        )
        evidence.append(
            EvidenceItem(
                source_agent="Variance Agent",
                metric="Current cost",
                value=_money(variance.current_cost, currency),
                detail="Current spend for the submitted cost period.",
            )
        )
        evidence.append(
            EvidenceItem(
                source_agent="Variance Agent",
                metric="Absolute variance",
                value=_money(variance.absolute_variance, currency),
                detail=f"Direction: {variance.direction}.",
            )
        )
        evidence.append(
            EvidenceItem(
                source_agent="Variance Agent",
                metric="Percentage variance",
                value=f"{variance.percentage_variance:+.2f}%",
                detail=(
                    f"Severity {variance.severity} using bands "
                    f"MEDIUM >= {variance.thresholds.get('medium_variance_percent')}% "
                    f"and HIGH >= {variance.thresholds.get('high_variance_percent')}%."
                ),
            )
        )

    ownership = context.ownership_status
    if ownership is not None:
        evidence.append(
            EvidenceItem(
                source_agent="Ownership & Tagging Agent",
                metric="Owner",
                value=ownership.owner or "missing",
                detail=(
                    "Ownership is recorded."
                    if ownership.owner_found
                    else "No accountable owner is recorded for this resource."
                ),
            )
        )
        evidence.append(
            EvidenceItem(
                source_agent="Ownership & Tagging Agent",
                metric="Required tags",
                value=(
                    "all present"
                    if ownership.required_tags_present
                    else f"missing {', '.join(ownership.missing_tags)}"
                ),
                detail=f"Required tags: {', '.join(ownership.required_tags)}.",
            )
        )

    budget = context.budget_flags
    if budget is not None:
        evidence.append(
            EvidenceItem(
                source_agent="Budget & Change Agent",
                metric="Budget threshold",
                value=_money(budget.budget_threshold, currency),
                detail=(
                    "Current spend is above budget."
                    if budget.budget_breached
                    else "Current spend is within budget."
                ),
            )
        )
        evidence.append(
            EvidenceItem(
                source_agent="Budget & Change Agent",
                metric="Budget utilisation",
                value=f"{budget.budget_utilisation_percent:.2f}%",
                detail=f"Budget excess {_money(budget.budget_excess, currency)}.",
            )
        )
        reference = budget.change_reference or "none recorded"
        evidence.append(
            EvidenceItem(
                source_agent="Budget & Change Agent",
                metric="Planned change",
                value="approved change recorded" if budget.planned_change else "none",
                detail=f"Change reference: {reference}.",
            )
        )

    return evidence
