
from app.models.cost_event import CostEvent
from app.services.context_builder import build_context


event = CostEvent(
    resource_id="VM-001",
    resource_name="Production Server",
    resource_type="Virtual Machine",
    cost_period_start="2026-12-01",
    cost_period_end="2026-12-31",
    current_cost=160000,
    baseline_cost=100000,
    budget_threshold=150000,
    owner="Development Team",
    tags={"environment": "production"},
    planned_change=True
)

context = build_context(event)

print(context.model_dump())
