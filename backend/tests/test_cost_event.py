from datetime import date

import pytest
from pydantic import ValidationError

from app.models.cost_event import CostEvent
from tests.conftest import build_event


def test_valid_event_defaults():
    event = build_event()
    assert event.currency == "USD"
    assert event.planned_change is False
    assert event.period_days() == 30


def test_tag_keys_are_normalised():
    event = build_event(tags={" Environment ": "prod", "TEAM": " platform "})
    assert event.tags == {"environment": "prod", "team": "platform"}


def test_negative_cost_is_rejected():
    with pytest.raises(ValidationError):
        build_event(current_cost=-1)


def test_zero_budget_is_rejected():
    with pytest.raises(ValidationError):
        build_event(budget_threshold=0)


def test_unknown_field_is_rejected():
    with pytest.raises(ValidationError):
        CostEvent(**build_event().model_dump(), unknown_field="x")


def test_invalid_date_type_is_rejected():
    with pytest.raises(ValidationError):
        build_event(cost_period_start="not-a-date")


def test_period_days_is_inclusive():
    event = build_event(
        cost_period_start=date(2026, 11, 1), cost_period_end=date(2026, 11, 1)
    )
    assert event.period_days() == 1
