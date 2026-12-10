from datetime import date

from app.models.cost_event import CostEvent
from app.agents.budget_change_agent import run_budget_change_check


event = CostEvent(
    resource_id="VM-001",
    resource_name="Production VM",
    resource_type="Virtual Machine",
    cost_period_start=date(2026, 12, 1),
    cost_period_end=date(2026, 12, 31),
    current_cost=250000,
    baseline_cost=100000,
    budget_threshold=200000,
    owner="Adhil",
    tags={
        "environment": "production",
        "team": "engineering",
        "cost_center": "CC-101"
    },
    planned_change=True
)

result = run_budget_change_check(event)
print(result.model_dump())