
from pydantic import BaseModel, Field
from typing import Literal


class ValidationOutput(BaseModel):
    is_valid: bool
    errors: list[str] = []


class VarianceOutput(BaseModel):
    absolute_variance: float
    percentage_variance: float
    severity: Literal["LOW", "MEDIUM", "HIGH"]


class OwnershipOutput(BaseModel):
    owner_found: bool
    required_tags_present: bool
    missing_tags: list[str] = []


class BudgetChangeOutput(BaseModel):
    budget_breached: bool
    planned_change: bool
    budget_excess: float


class DecisionOutput(BaseModel):
    actions: list[
        Literal[
            "NO_ACTION",
            "OWNER_REVIEW",
            "INVESTIGATE_SPIKE",
            "TAGGING_FIX",
            "BUDGET_ESCALATION"
        ]
    ] = Field(default_factory=list)

    triggered_rules: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
