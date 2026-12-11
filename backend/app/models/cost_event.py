"""Business input model for AA014 Cloud Cost Anomaly Review Intelligence."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CostEvent(BaseModel):
    """One resource/subscription cost snapshot submitted for review.

    This is the business input described in the Product Bible: resource
    identity, cost period, baseline and current spend, budget threshold,
    ownership/tags and a known planned-change indicator.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    resource_id: str = Field(min_length=1, description="Cloud resource identifier.")
    resource_name: str = Field(min_length=1, description="Human readable name.")
    resource_type: str = Field(
        min_length=1, description="Resource family, for example Compute or Storage."
    )
    subscription_id: str | None = Field(
        default=None, description="Subscription or billing account reference."
    )
    currency: str = Field(default="USD", min_length=3, max_length=3)

    cost_period_start: date
    cost_period_end: date

    baseline_cost: float = Field(ge=0, description="Historical baseline for the period.")
    current_cost: float = Field(ge=0, description="Current spend for the period.")
    budget_threshold: float = Field(gt=0, description="Configured budget for the period.")

    owner: str | None = Field(default=None, description="Accountable owner or team.")
    tags: dict[str, str] = Field(
        default_factory=dict, description="Cost-allocation metadata."
    )

    planned_change: bool = Field(
        default=False,
        description="True when an approved planned change covers this period.",
    )
    change_reference: str | None = Field(
        default=None, description="Change record identifier, for example CHG-1042."
    )
    change_note: str | None = Field(
        default=None, description="Short description of the planned change."
    )

    @field_validator("tags")
    @classmethod
    def _normalise_tags(cls, value: dict[str, str]) -> dict[str, str]:
        normalised: dict[str, str] = {}
        for key, raw_value in value.items():
            clean_key = str(key).strip().lower()
            if not clean_key:
                continue
            normalised[clean_key] = str(raw_value).strip()
        return normalised

    def period_days(self) -> int:
        """Inclusive number of days in the cost period."""
        return (self.cost_period_end - self.cost_period_start).days + 1
