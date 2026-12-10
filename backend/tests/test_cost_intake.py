
from app.models.cost_event import CostEvent
from app.agents.cost_inatake_agent import run_cost_intake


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

validated_event, validation_result = run_cost_intake(event)

print("Validated Event:")
print(validated_event.model_dump() if validated_event else None)

print("\nValidation Result:")
print(validation_result.model_dump())

