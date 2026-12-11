import pytest

from app.services.sample_data import ANOMALIES, SCENARIOS
from app.services.workflow_orchestrator import run_scenario


@pytest.mark.parametrize("scenario_id", list(SCENARIOS))
def test_scenario_matches_expected_actions(policy, scenario_id):
    scenario = SCENARIOS[scenario_id]
    context = run_scenario(scenario_id, policy=policy)

    assert context is not None
    assert context.status == "COMPLETED"
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == scenario.expected_actions


def test_scenario_a_expected_growth(policy):
    context = run_scenario("A_EXPECTED_GROWTH", policy=policy)

    assert context is not None
    assert context.variance_metrics is not None
    assert context.variance_metrics.severity == "MEDIUM"
    assert context.budget_flags is not None
    assert context.budget_flags.planned_change is True
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == ["OWNER_REVIEW"]


def test_scenario_b_unexplained_spike(policy):
    context = run_scenario("B_UNEXPLAINED_SPIKE", policy=policy)

    assert context is not None
    assert context.variance_metrics is not None
    assert context.variance_metrics.severity == "HIGH"
    assert context.budget_flags is not None
    assert context.budget_flags.planned_change is False
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == ["INVESTIGATE_SPIKE"]


def test_scenario_c_budget_breach(policy):
    context = run_scenario("C_BUDGET_BREACH", policy=policy)

    assert context is not None
    assert context.budget_flags is not None
    assert context.budget_flags.budget_breached is True
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == ["BUDGET_ESCALATION"]
    assert "R03_BUDGET_THRESHOLD_BREACH" in context.final_recommendation.triggered_rules


def test_scenario_d_simultaneous_findings(policy):
    context = run_scenario("D_SIMULTANEOUS_FINDINGS", policy=policy)

    assert context is not None
    decision = context.final_recommendation
    assert decision is not None
    assert decision.actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert decision.triggered_rules == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert decision.priority == "HIGH"


def test_scenario_e_no_action(policy):
    context = run_scenario("E_NO_ACTION", policy=policy)

    assert context is not None
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == ["NO_ACTION"]


def test_every_anomaly_has_history_and_scenario():
    assert len(ANOMALIES) == len(SCENARIOS)
    for anomaly in ANOMALIES:
        assert anomaly.history, anomaly.resource_id
        assert anomaly.scenario_id in SCENARIOS
        assert anomaly.expected_actions == SCENARIOS[anomaly.scenario_id].expected_actions
