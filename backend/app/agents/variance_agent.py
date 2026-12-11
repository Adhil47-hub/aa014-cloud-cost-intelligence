"""Variance Agent.

One responsibility: calculate absolute and percentage variance and classify
its severity with the configured deterministic bands.
"""

from __future__ import annotations

from app.config import FinOpsPolicy
from app.models.agent_outputs import VarianceOutput
from app.models.cost_event import CostEvent

AGENT_NAME = "Variance Agent"


def run_variance_analysis(event: CostEvent, policy: FinOpsPolicy) -> VarianceOutput:
    """Calculate variance metrics for an already validated cost event."""
    baseline = round(event.baseline_cost, 2)
    current = round(event.current_cost, 2)
    absolute_variance = round(current - baseline, 2)

    if baseline > 0:
        percentage_variance = round((absolute_variance / baseline) * 100, 2)
    else:  # Defensive: the Cost Intake Agent rejects a zero baseline.
        percentage_variance = 0.0

    if absolute_variance > 0:
        direction = "INCREASE"
    elif absolute_variance < 0:
        direction = "DECREASE"
    else:
        direction = "FLAT"

    return VarianceOutput(
        baseline_cost=baseline,
        current_cost=current,
        absolute_variance=absolute_variance,
        percentage_variance=percentage_variance,
        direction=direction,
        severity=policy.severity_for(percentage_variance),  # type: ignore[arg-type]
        thresholds={
            "medium_variance_percent": policy.medium_variance_percent,
            "high_variance_percent": policy.high_variance_percent,
        },
    )
