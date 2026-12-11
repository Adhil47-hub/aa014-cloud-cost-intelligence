"""Cost Intake Agent.

One responsibility: validate and normalise the incoming cost event.

Business validation (not transport validation) lives here: cost period order
and length, required identifiers, numeric sanity and baseline usability.
Pydantic already rejects wrong types and negative numbers at the API
boundary; the agent repeats the critical checks so that a workflow created
in code cannot bypass them.
"""

from __future__ import annotations

import math

from app.config import FinOpsPolicy
from app.models.agent_outputs import ValidationOutput
from app.models.cost_event import CostEvent

AGENT_NAME = "Cost Intake Agent"

CHECKED_FIELDS = [
    "resource_id",
    "resource_name",
    "resource_type",
    "cost_period_start",
    "cost_period_end",
    "baseline_cost",
    "current_cost",
    "budget_threshold",
]


def run_cost_intake(
    event: CostEvent, policy: FinOpsPolicy
) -> tuple[CostEvent | None, ValidationOutput]:
    """Return (validated_event, validation_result).

    ``validated_event`` is ``None`` when the event is invalid, so that no
    downstream agent can build a recommendation on incomplete data.
    """
    errors: list[str] = []
    warnings: list[str] = []

    for field_name in ("resource_id", "resource_name", "resource_type"):
        if not getattr(event, field_name).strip():
            errors.append(f"{field_name} is required.")

    if event.cost_period_end < event.cost_period_start:
        errors.append(
            "cost_period_end must be on or after cost_period_start "
            f"({event.cost_period_start} > {event.cost_period_end})."
        )

    period_days = event.period_days()
    if period_days <= 0:
        errors.append("The cost period must cover at least one day.")
    elif period_days > policy.max_period_days:
        errors.append(
            f"Cost period covers {period_days} days; the maximum accepted "
            f"period is {policy.max_period_days} days."
        )

    for field_name in ("baseline_cost", "current_cost", "budget_threshold"):
        value = getattr(event, field_name)
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            errors.append(f"{field_name} must be a finite number.")
        elif value < 0:
            errors.append(f"{field_name} cannot be negative.")

    if event.baseline_cost == 0:
        errors.append(
            "baseline_cost must be greater than zero so that percentage "
            "variance can be calculated."
        )

    if event.budget_threshold <= 0:
        errors.append("budget_threshold must be greater than zero.")

    if event.current_cost == 0:
        warnings.append("current_cost is zero for the period; review the data feed.")

    if event.planned_change and not (event.change_reference or "").strip():
        warnings.append(
            "A planned change is flagged but no change_reference is recorded."
        )

    validation = ValidationOutput(
        is_valid=not errors,
        errors=errors,
        warnings=warnings,
        checked_fields=list(CHECKED_FIELDS),
        period_days=period_days if period_days > 0 else None,
    )

    if not validation.is_valid:
        return None, validation

    validated_event = event.model_copy(
        update={
            "owner": event.owner.strip() if event.owner and event.owner.strip() else None,
            "change_reference": (
                event.change_reference.strip()
                if event.change_reference and event.change_reference.strip()
                else None
            ),
            "currency": event.currency.upper(),
        }
    )
    return validated_event, validation
