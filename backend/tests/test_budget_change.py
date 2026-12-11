from app.agents.budget_change_agent import build_change_context, run_budget_change_check


def test_budget_breach_is_detected(policy, make_event):
    event = make_event(current_cost=25_000, budget_threshold=20_000)
    result = run_budget_change_check(event, policy)

    assert result.budget_breached is True
    assert result.budget_excess == 5_000
    assert result.budget_utilisation_percent == 125.0


def test_spend_equal_to_budget_is_not_a_breach(policy, make_event):
    result = run_budget_change_check(
        make_event(current_cost=20_000, budget_threshold=20_000), policy
    )

    assert result.budget_breached is False
    assert result.budget_excess == 0
    assert result.budget_utilisation_percent == 100.0


def test_spend_within_budget(policy, make_event):
    result = run_budget_change_check(
        make_event(current_cost=15_000, budget_threshold=20_000), policy
    )

    assert result.budget_breached is False
    assert result.budget_excess == 0
    assert result.budget_utilisation_percent == 75.0


def test_planned_change_context_is_structured(policy, make_event):
    event = make_event(
        planned_change=True,
        change_reference="CHG-2001",
        change_note="Approved resize",
    )
    result = run_budget_change_check(event, policy)
    context = build_change_context(event, result)

    assert result.planned_change is True
    assert result.change_status == "APPROVED_CHANGE_RECORDED"
    assert result.change_reference == "CHG-2001"
    assert context["change_reference"] == "CHG-2001"
    assert context["change_note"] == "Approved resize"
    assert context["cost_period_start"] == "2026-11-01"


def test_no_planned_change(policy, event):
    result = run_budget_change_check(event, policy)

    assert result.planned_change is False
    assert result.change_status == "NO_CHANGE_RECORDED"
    assert result.change_reference is None
