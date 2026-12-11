from app.agents.ownership_tagging_agent import run_ownership_check
from app.config import FinOpsPolicy


def test_complete_metadata_is_compliant(policy, event):
    result = run_ownership_check(event, policy)

    assert result.owner_found is True
    assert result.required_tags_present is True
    assert result.missing_tags == []
    assert result.is_compliant is True


def test_missing_owner_is_reported(policy, make_event):
    result = run_ownership_check(make_event(owner=None), policy)

    assert result.owner_found is False
    assert result.is_compliant is False
    assert "owner" in result.missing_metadata


def test_missing_tags_are_listed(policy, make_event):
    result = run_ownership_check(
        make_event(tags={"environment": "production", "team": "platform"}),
        policy,
    )

    assert result.required_tags_present is False
    assert result.missing_tags == ["cost_center"]
    assert result.missing_metadata == ["tag:cost_center"]


def test_blank_tag_value_counts_as_missing(policy, make_event):
    result = run_ownership_check(
        make_event(
            tags={"environment": "production", "team": "  ", "cost_center": "CC-1"}
        ),
        policy,
    )

    assert result.missing_tags == ["team"]


def test_required_tags_come_from_policy(make_event):
    custom = FinOpsPolicy(required_tags=["application", "owner_team"])
    result = run_ownership_check(
        make_event(tags={"application": "billing", "owner_team": "finops"}),
        custom,
    )

    assert result.required_tags == ["application", "owner_team"]
    assert result.is_compliant is True
