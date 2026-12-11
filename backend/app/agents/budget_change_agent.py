"""Budget & Change Agent.

One responsibility: check the configured budget threshold and report the
known planned-change context. It does not decide an action.
"""

from __future__ import annotations

from app.config import FinOpsPolicy
from app.models.agent_outputs import BudgetChangeOutput
from app.models.cost_event import CostEvent

AGENT_NAME = "Budget & Change Agent"


def run_budget_change_check(
    event: CostEvent, policy: FinOpsPolicy | None = None
) -> BudgetChangeOutput:
    """Compare current spend with the budget and record planned-change context."""
    budget_threshold = round(event.budget_threshold, 2)
    current_cost = round(event.current_cost, 2)

    budget_excess = round(max(current_cost - budget_threshold, 0.0), 2)
    # Assumption: a breach happens only when spend is strictly above budget.
    budget_breached = current_cost > budget_threshold

    utilisation = round((current_cost / budget_threshold) * 100, 2)

    planned_change = bool(event.planned_change)
    change_reference = event.change_reference or None

    return BudgetChangeOutput(
        budget_threshold=budget_threshold,
        current_cost=current_cost,
        budget_breached=budget_breached,
        budget_excess=budget_excess,
        budget_utilisation_percent=utilisation,
        planned_change=planned_change,
        change_reference=change_reference,
        change_note=event.change_note,
        change_status=(
            "APPROVED_CHANGE_RECORDED" if planned_change else "NO_CHANGE_RECORDED"
        ),
    )


def build_change_context(
    event: CostEvent, budget_change: BudgetChangeOutput
) -> dict:
    """Change context stored in the shared workflow context."""
    return {
        "planned_change": budget_change.planned_change,
        "change_status": budget_change.change_status,
        "change_reference": budget_change.change_reference,
        "change_note": budget_change.change_note,
        "cost_period_start": event.cost_period_start.isoformat(),
        "cost_period_end": event.cost_period_end.isoformat(),
        "budget_threshold": budget_change.budget_threshold,
        "current_cost": budget_change.current_cost,
        "budget_excess": budget_change.budget_excess,
    }
