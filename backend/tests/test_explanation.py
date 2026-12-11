from datetime import date

from app.agents.finops_decision_agent import run_finops_decision
from app.services.explanation_service import build_explanation
from app.services.sample_data import SCENARIO_B
from app.services.workflow_orchestrator import run_workflow
from tests.helpers import make_context


def test_explanation_mentions_every_action(policy, make_event):
    context = make_context(
        make_event(owner=None, tags={}, current_cost=20_000, budget_threshold=12_000),
        policy,
    )
    context.final_recommendation = run_finops_decision(context, policy)
    explanation = build_explanation(context)

    assert "TAGGING_FIX" in explanation.headline
    assert "BUDGET_ESCALATION" in explanation.headline
    assert "INVESTIGATE_SPIKE" in explanation.headline
    assert explanation.rule_reasons
    assert explanation.guardrails


def test_explanation_is_grounded_in_agent_outputs(policy):
    context = run_workflow(SCENARIO_B.event, policy=policy)

    explanation = context.explanation
    assert explanation is not None
    variance_text = f"{context.variance_metrics.percentage_variance:+.2f}%"
    assert any(variance_text in line for line in explanation.narrative)
    assert any(
        "Variance Agent" == item.source_agent for item in explanation.evidence
    )
    assert "Agents executed: Cost Intake Agent" in " ".join(explanation.narrative)


def test_explanation_for_invalid_input(policy, make_event):
    context = run_workflow(
        make_event(
            cost_period_start=date(2026, 11, 30), cost_period_end=date(2026, 11, 1)
        ),
        policy=policy,
    )

    explanation = context.explanation
    assert explanation is not None
    assert "rejected" in explanation.headline.lower()
    assert explanation.narrative
    assert explanation.evidence == []


def test_explanation_records_missing_change_reference(policy, make_event):
    context = run_workflow(
        make_event(
            baseline_cost=10_000,
            current_cost=13_000,
            planned_change=True,
            change_reference=None,
        ),
        policy=policy,
    )

    explanation = context.explanation
    assert explanation is not None
    assert any("change_reference" in limitation for limitation in explanation.limitations)
    assert any(
        "recorded" in line.lower()
        for line in explanation.narrative
    )


def test_explanation_has_no_recommendation_without_decision(policy, event):
    context = make_context(event, policy)
    explanation = build_explanation(context)

    assert "No recommendation" in explanation.headline
    assert explanation.evidence == []
