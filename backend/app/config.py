"""Deterministic FinOps policy for AA014.

Every business threshold that the agents use lives here, so that the same
valid input always produces the same result for the same policy.

The policy can be overridden with environment variables (see
``load_policy_from_env``).  The Product Bible does not fix numeric bands, so
the defaults are documented assumptions:

* ``medium_variance_percent = 20`` - a change of 20% to 49.99% is MEDIUM.
* ``high_variance_percent = 50``  - a change of 50% or more is HIGH.
* severity is calculated on the *absolute* size of the change, while the
  ``direction`` of the change is reported separately by the Variance Agent.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Mapping

from pydantic import BaseModel, Field, model_validator

ENV_PREFIX = "AA014_"

DEFAULT_REQUIRED_TAGS: tuple[str, ...] = ("environment", "team", "cost_center")


class FinOpsPolicy(BaseModel):
    """Configuration used by the deterministic agents and the decision engine."""

    required_tags: list[str] = Field(
        default_factory=lambda: list(DEFAULT_REQUIRED_TAGS),
        description="Tags that a resource must carry for cost allocation.",
    )
    medium_variance_percent: float = Field(
        default=20.0, ge=0, description="Lower bound of the MEDIUM variance band."
    )
    high_variance_percent: float = Field(
        default=50.0, ge=0, description="Lower bound of the HIGH variance band."
    )
    max_period_days: int = Field(
        default=31,
        ge=1,
        description="Longest cost period accepted by the Cost Intake Agent.",
    )
    allow_automated_resource_shutdown: bool = Field(
        default=False,
        description="Guardrail. The MVP never changes or shuts down cloud resources.",
    )

    @model_validator(mode="after")
    def _check_bands(self) -> "FinOpsPolicy":
        if self.high_variance_percent < self.medium_variance_percent:
            raise ValueError(
                "high_variance_percent must be greater than or equal to "
                "medium_variance_percent"
            )
        if not self.required_tags:
            raise ValueError("required_tags must contain at least one tag name")
        return self

    def severity_for(self, percentage_variance: float) -> str:
        """Return LOW, MEDIUM or HIGH for a percentage change (absolute size)."""
        magnitude = abs(percentage_variance)
        if magnitude >= self.high_variance_percent:
            return "HIGH"
        if magnitude >= self.medium_variance_percent:
            return "MEDIUM"
        return "LOW"

    def as_report(self) -> dict:
        """Small dict used in explanations and audit records."""
        return {
            "required_tags": list(self.required_tags),
            "medium_variance_percent": self.medium_variance_percent,
            "high_variance_percent": self.high_variance_percent,
            "max_period_days": self.max_period_days,
            "allow_automated_resource_shutdown": self.allow_automated_resource_shutdown,
        }


def load_policy_from_env(environ: Mapping[str, str] | None = None) -> FinOpsPolicy:
    """Build a policy from environment variables, falling back to defaults."""
    env = os.environ if environ is None else environ
    overrides: dict = {}

    if raw := env.get(f"{ENV_PREFIX}MEDIUM_VARIANCE_PERCENT"):
        overrides["medium_variance_percent"] = float(raw)
    if raw := env.get(f"{ENV_PREFIX}HIGH_VARIANCE_PERCENT"):
        overrides["high_variance_percent"] = float(raw)
    if raw := env.get(f"{ENV_PREFIX}MAX_PERIOD_DAYS"):
        overrides["max_period_days"] = int(raw)
    if raw := env.get(f"{ENV_PREFIX}REQUIRED_TAGS"):
        overrides["required_tags"] = [
            tag.strip().lower() for tag in raw.split(",") if tag.strip()
        ]

    return FinOpsPolicy(**overrides)


@lru_cache(maxsize=1)
def get_policy() -> FinOpsPolicy:
    """Process-wide policy (read once from the environment)."""
    return load_policy_from_env()
