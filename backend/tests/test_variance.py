import pytest

from app.agents.variance_agent import run_variance_analysis
from app.config import FinOpsPolicy


def test_variance_calculation(policy, make_event):
    event = make_event(baseline_cost=100_000, current_cost=160_000)
    result = run_variance_analysis(event, policy)

    assert result.absolute_variance == 60_000
    assert result.percentage_variance == 60.0
    assert result.direction == "INCREASE"
    assert result.severity == "HIGH"


@pytest.mark.parametrize(
    ("current_cost", "expected"),
    [
        (10_500, "LOW"),
        (11_000, "LOW"),
        (12_000, "MEDIUM"),
        (14_999, "MEDIUM"),
        (15_000, "HIGH"),
    ],
)
def test_severity_bands(policy, make_event, current_cost, expected):
    result = run_variance_analysis(
        make_event(baseline_cost=10_000, current_cost=current_cost), policy
    )
    assert result.severity == expected


def test_decrease_is_reported_but_not_a_spike(policy, make_event):
    result = run_variance_analysis(
        make_event(baseline_cost=10_000, current_cost=4_000), policy
    )

    assert result.absolute_variance == -6_000
    assert result.percentage_variance == -60.0
    assert result.direction == "DECREASE"
    assert result.severity == "HIGH"


def test_flat_variance(policy, make_event):
    result = run_variance_analysis(
        make_event(baseline_cost=10_000, current_cost=10_000), policy
    )

    assert result.absolute_variance == 0
    assert result.percentage_variance == 0.0
    assert result.direction == "FLAT"
    assert result.severity == "LOW"


def test_thresholds_are_configurable(make_event):
    strict = FinOpsPolicy(medium_variance_percent=10, high_variance_percent=25)
    result = run_variance_analysis(
        make_event(baseline_cost=10_000, current_cost=12_000), strict
    )

    assert result.severity == "MEDIUM"
    assert result.thresholds == {
        "medium_variance_percent": 10.0,
        "high_variance_percent": 25.0,
    }


def test_invalid_threshold_order_is_rejected():
    with pytest.raises(ValueError):
        FinOpsPolicy(medium_variance_percent=50, high_variance_percent=10)
