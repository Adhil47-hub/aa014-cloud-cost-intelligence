from app.agents.finops_decision_agent import DECISION_RULES, run_finops_decision
from app.config import FinOpsPolicy
from app.models.agent_outputs import ACTION_ORDER
from app.models.workflow_context import WorkflowContext
from app.services.context_builder import build_context
from tests.helpers import make_context


def _decide(event, policy):
    return run_finops_decision(make_context(event, policy), policy)


def test_missing_owner_triggers_tagging_fix(policy, make_event):
    decision = _decide(make_event(owner=None), policy)

    assert decision.actions == ["TAGGING_FIX"]
    assert "R01_OWNER_MISSING" in decision.triggered_rules
    assert decision.decision_status == "RECOMMENDED"


def test_missing_tags_triggers_tagging_fix(policy, make_event):
    decision = _decide(make_event(tags={"environment": "production"}), policy)

    assert decision.actions == ["TAGGING_FIX"]
    assert "R02_REQUIRED_TAGS_MISSING" in decision.triggered_rules


def test_budget_breach_triggers_escalation(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=12_000, current_cost=12_000, budget_threshold=11_000
        ),
        policy,
    )

    assert decision.actions == ["BUDGET_ESCALATION"]
    assert decision.triggered_rules == ["R03_BUDGET_THRESHOLD_BREACH"]


def test_large_unexplained_variance_triggers_investigation(policy, make_event):
    decision = _decide(
        make_event(baseline_cost=10_000, current_cost=18_000), policy
    )

    assert decision.actions == ["INVESTIGATE_SPIKE"]
    assert decision.triggered_rules == ["R04_LARGE_UNEXPLAINED_VARIANCE"]


def test_moderate_unexplained_variance_goes_to_owner(policy, make_event):
    decision = _decide(
        make_event(baseline_cost=10_000, current_cost=13_000), policy
    )

    assert decision.actions == ["OWNER_REVIEW"]
    assert "R05_MODERATE_UNEXPLAINED_VARIANCE" in decision.triggered_rules


def test_approved_change_explains_variance(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=10_000,
            current_cost=12_000,
            planned_change=True,
            change_reference="CHG-1",
        ),
        policy,
    )

    assert decision.actions == ["OWNER_REVIEW"]
    assert decision.triggered_rules == ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"]
    assert "R04_LARGE_UNEXPLAINED_VARIANCE" not in decision.triggered_rules
    assert "R05_MODERATE_UNEXPLAINED_VARIANCE" not in decision.triggered_rules


def test_approved_change_with_low_variance_leads_to_no_action(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=10_000,
            current_cost=10_100,
            planned_change=True,
            change_reference="CHG-2",
        ),
        policy,
    )

    assert decision.actions == ["NO_ACTION"]
    assert decision.triggered_rules == ["R07_NO_FINDINGS"]


def test_simultaneous_findings_keep_every_rule_and_action(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=10_000,
            current_cost=23_000,
            budget_threshold=15_000,
            owner=None,
            tags={"environment": "production"},
        ),
        policy,
    )

    assert decision.actions == ["TAGGING_FIX", "BUDGET_ESCALATION", "INVESTIGATE_SPIKE"]
    assert decision.triggered_rules == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert len(decision.reasons) == 4
    assert decision.priority == "HIGH"


def test_budget_breach_and_explained_change_are_both_reported(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=10_000,
            current_cost=12_500,
            budget_threshold=11_000,
            planned_change=True,
            change_reference="CHG-3",
        ),
        policy,
    )

    assert decision.actions == ["BUDGET_ESCALATION", "OWNER_REVIEW"]
    assert decision.triggered_rules == [
        "R03_BUDGET_THRESHOLD_BREACH",
        "R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE",
    ]


def test_every_rule_is_evaluated(policy, make_event):
    decision = _decide(make_event(owner=None), policy)

    evaluated_ids = [evaluation.rule_id for evaluation in decision.rule_evaluations]
    assert evaluated_ids == [rule.rule_id for rule in DECISION_RULES]
    assert len(decision.rule_evaluations) == len(DECISION_RULES)
    triggered = [e for e in decision.rule_evaluations if e.triggered]
    assert [e.rule_id for e in triggered] == decision.triggered_rules


def test_actions_follow_the_fixed_reporting_order(policy, make_event):
    decision = _decide(
        make_event(
            baseline_cost=10_000,
            current_cost=20_000,
            budget_threshold=12_000,
            owner=None,
            tags={},
        ),
        policy,
    )
    positions = [ACTION_ORDER.index(action) for action in decision.actions]
    assert positions == sorted(positions)


def test_invalid_input_produces_no_recommendation(policy, make_event):
    decision = _decide(make_event(baseline_cost=0), policy)

    assert decision.decision_status == "INVALID_INPUT"
    assert decision.is_actionable is False
    assert decision.actions == []
    assert decision.triggered_rules == ["R00_INPUT_VALIDATION_FAILED"]
    assert any("baseline_cost" in reason for reason in decision.reasons)


def test_incomplete_context_produces_no_recommendation(policy, event):
    context = make_context(event, policy)
    context.variance_metrics = None

    decision = run_finops_decision(context, policy)

    assert decision.decision_status == "INCOMPLETE"
    assert decision.actions == []
    assert decision.triggered_rules == ["R90_WORKFLOW_INCOMPLETE"]
    assert any("variance_metrics" in reason for reason in decision.reasons)


def test_decision_is_deterministic(policy, make_event):
    event = make_event(
        baseline_cost=10_000,
        current_cost=23_000,
        budget_threshold=15_000,
        owner=None,
        tags={},
    )
    first = run_finops_decision(make_context(event, policy), policy).model_dump()
    second = run_finops_decision(make_context(event, policy), policy).model_dump()

    assert first == second


def test_no_automated_resource_action(policy, make_event):
    decision = _decide(
        make_event(baseline_cost=10_000, current_cost=50_000, owner=None), policy
    )

    assert decision.automated_shutdown is False
    assert all("never shuts down" in guardrail for guardrail in decision.guardrails[:1])
    assert all("SHUTDOWN" not in action for action in decision.actions)


def test_context_is_never_mutated_by_the_decision_agent(policy, event):
    context = make_context(event, policy)
    before: WorkflowContext = context.model_copy(deep=True)

    run_finops_decision(context, policy)

    assert context.model_dump() == before.model_dump()


def test_evidence_only_contains_agent_facts(policy, make_event):
    decision = _decide(make_event(owner=None), policy)
    metrics = {item.metric for item in decision.evidence}

    assert {
        "Baseline cost",
        "Current cost",
        "Absolute variance",
        "Percentage variance",
        "Owner",
        "Required tags",
        "Budget threshold",
        "Budget utilisation",
        "Planned change",
    } == metrics


def test_custom_policy_changes_severity_band(make_event):
    strict = FinOpsPolicy(medium_variance_percent=5, high_variance_percent=10)
    decision = run_finops_decision(
        make_context(make_event(baseline_cost=10_000, current_cost=13_000), strict),
        strict,
    )

    assert decision.actions == ["INVESTIGATE_SPIKE"]
