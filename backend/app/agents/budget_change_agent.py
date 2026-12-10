from app.models.cost_event import CostEvent
from app.models.agent_outputs import BudgetChangeOutput


def run_budget_change_check(event: CostEvent) -> BudgetChangeOutput:

    budget_breached = event.current_cost > event.budget_threshold

    budget_excess = max(
        event.current_cost - event.budget_threshold,
        0
    )

    return BudgetChangeOutput(
        budget_breached=budget_breached,
        planned_change=event.planned_change,
        budget_excess=budget_excess
    )