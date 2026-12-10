
from app.models.cost_event import CostEvent
from app.models.agent_outputs import VarianceOutput


def run_variance_analysis(event: CostEvent) -> VarianceOutput:

    absolute_variance = event.current_cost - event.baseline_cost

    if event.baseline_cost == 0:
        percentage_variance = 0.0
    else:
        percentage_variance = (
            absolute_variance / event.baseline_cost
        ) * 100

    # Temporary severity thresholds.
    # These will become configurable decision policies.
    if percentage_variance >= 50:
        severity = "HIGH"
    elif percentage_variance >= 20:
        severity = "MEDIUM"
    else:
        severity = "LOW"

    return VarianceOutput(
        absolute_variance=absolute_variance,
        percentage_variance=round(percentage_variance, 2),
        severity=severity
    )
