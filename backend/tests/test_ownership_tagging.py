from datetime import date

from app.models.cost_event import CostEvent
from app.agents.ownership_tagging_agent import run_ownership_check


event = CostEvent(
    resource_id="VM-001",
    resource_name="Production VM",
    resource_type="Virtual Machine",
    cost_period_start=date(2026, 12, 1),
    cost_period_end=date(2026, 12, 31),
    current_cost=160000,
    baseline_cost=100000,
    budget_threshold=200000,
    owner="Adhil",
    tags={
        "environment": "production",
        "team": "engineering",
        "cost_center": "CC-101"
    }
)

result = run_ownership_check(event)
print(result.model_dump())