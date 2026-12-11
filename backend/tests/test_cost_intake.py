from datetime import date

import pytest

from app.agents.cost_intake_agent import run_cost_intake
from app.config import FinOpsPolicy
from app.models.cost_event import CostEvent


def test_valid_event_is_accepted(policy, event):
    validated_event, validation = run_cost_intake(event, policy)

    assert validation.is_valid is True
    assert validation.errors == []
    assert validation.period_days == 30
    assert validated_event is not None
    assert validated_event.resource_id == event.resource_id


def test_reversed_cost_period_is_rejected(policy, make_event):
    event = make_event(
        cost_period_start=date(2026, 11, 30), cost_period_end=date(2026, 11, 1)
    )
    validated_event, validation = run_cost_intake(event, policy)

    assert validation.is_valid is False
    assert validated_event is None
    assert any("cost_period_end" in message for message in validation.errors)


def test_zero_baseline_is_rejected(policy, make_event):
    validated_event, validation = run_cost_intake(make_event(baseline_cost=0), policy)

    assert validation.is_valid is False
    assert validated_event is None
    assert any("baseline_cost" in message for message in validation.errors)


def test_period_longer_than_policy_limit_is_rejected(policy, make_event):
    event = make_event(
        cost_period_start=date(2026, 10, 1), cost_period_end=date(2026, 11, 30)
    )
    _, validation = run_cost_intake(event, policy)

    assert validation.is_valid is False
    assert any("maximum accepted period" in message for message in validation.errors)


def test_blank_resource_id_is_rejected(policy, event):
    # Built around the Pydantic guard to prove the agent check is independent.
    broken = event.model_copy(update={"resource_id": "   "})
    _, validation = run_cost_intake(broken, policy)

    assert validation.is_valid is False
    assert any("resource_id" in message for message in validation.errors)


def test_blank_owner_is_normalised_not_rejected(policy, make_event):
    validated_event, validation = run_cost_intake(make_event(owner="   "), policy)

    assert validation.is_valid is True
    assert validated_event is not None
    assert validated_event.owner is None


def test_planned_change_without_reference_produces_warning(policy, make_event):
    _, validation = run_cost_intake(make_event(planned_change=True), policy)

    assert validation.is_valid is True
    assert any("change_reference" in warning for warning in validation.warnings)


def test_currency_is_upper_cased(policy, make_event):
    validated_event, _ = run_cost_intake(make_event(currency="usd"), policy)
    assert validated_event is not None
    assert validated_event.currency == "USD"


def test_intake_is_deterministic(policy, event):
    first = run_cost_intake(event, policy)[1].model_dump()
    second = run_cost_intake(event, policy)[1].model_dump()
    assert first == second
