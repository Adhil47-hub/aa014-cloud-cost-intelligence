"""Structured contracts exchanged by the AA014 agents."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ActionType = Literal[
    "NO_ACTION",
    "OWNER_REVIEW",
    "INVESTIGATE_SPIKE",
    "TAGGING_FIX",
    "BUDGET_ESCALATION",
]

Severity = Literal["LOW", "MEDIUM", "HIGH"]

# Actions are always reported in this fixed order so that identical inputs
# produce identical output.  The order is a reporting order only: it does not
# give one rule priority over another.
ACTION_ORDER: tuple[ActionType, ...] = (
    "TAGGING_FIX",
    "BUDGET_ESCALATION",
    "INVESTIGATE_SPIKE",
    "OWNER_REVIEW",
    "NO_ACTION",
)


class ValidationOutput(BaseModel):
    """Result of the Cost Intake Agent."""

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checked_fields: list[str] = Field(default_factory=list)
    period_days: int | None = None


class VarianceOutput(BaseModel):
    """Result of the Variance Agent."""

    baseline_cost: float
    current_cost: float
    absolute_variance: float
    percentage_variance: float
    direction: Literal["INCREASE", "DECREASE", "FLAT"]
    severity: Severity
    thresholds: dict[str, float] = Field(default_factory=dict)


class OwnershipOutput(BaseModel):
    """Result of the Ownership & Tagging Agent."""

    owner: str | None = None
    owner_found: bool
    required_tags: list[str] = Field(default_factory=list)
    missing_tags: list[str] = Field(default_factory=list)
    required_tags_present: bool
    is_compliant: bool
    missing_metadata: list[str] = Field(
        default_factory=list, description="Human readable list of gaps."
    )


class BudgetChangeOutput(BaseModel):
    """Result of the Budget & Change Agent."""

    budget_threshold: float
    current_cost: float
    budget_breached: bool
    budget_excess: float
    budget_utilisation_percent: float
    planned_change: bool
    change_reference: str | None = None
    change_note: str | None = None
    change_status: Literal["APPROVED_CHANGE_RECORDED", "NO_CHANGE_RECORDED"] = (
        "NO_CHANGE_RECORDED"
    )


class RuleEvaluation(BaseModel):
    """Outcome of one deterministic rule. Every rule is evaluated."""

    rule_id: str
    description: str
    triggered: bool
    action: ActionType
    reason: str = ""


class EvidenceItem(BaseModel):
    """One grounded fact taken from an agent output."""

    source_agent: str
    metric: str
    value: str
    detail: str = ""


class DecisionOutput(BaseModel):
    """Structured recommendation from the FinOps Decision Agent."""

    decision_status: Literal["RECOMMENDED", "INVALID_INPUT", "INCOMPLETE"] = (
        "RECOMMENDED"
    )
    is_actionable: bool = True
    actions: list[ActionType] = Field(default_factory=list)
    triggered_rules: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    rule_evaluations: list[RuleEvaluation] = Field(default_factory=list)
    priority: Severity = "LOW"
    score: int = Field(default=0, ge=0, le=100)
    guardrails: list[str] = Field(default_factory=list)
    automated_shutdown: bool = False
