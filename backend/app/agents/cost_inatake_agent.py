from app.models.cost_event import CostEvent
from app.models.agent_outputs import ValidationOutput


def run_cost_intake(event: CostEvent) -> tuple[CostEvent | None, ValidationOutput]:
    errors = []

    if event.cost_period_end < event.cost_period_start:
        errors.append("Invalid cost period")

    if not event.resource_id.strip():
        errors.append("Resource ID is missing")

    if event.current_cost < 0 or event.baseline_cost < 0:
        errors.append("Cost values cannot be negative")

    validation = ValidationOutput(
        is_valid=len(errors) == 0,
        errors=errors
    )

    validated_event = event if validation.is_valid else None

    return validated_event, validation