"""FinOps Decision Agent - deterministic decision engine.

Design rules (Product Bible section 12 and 13):

* Every rule is evaluated independently.  There is no priority hierarchy and
  no rule can suppress another rule.
* All triggered rules and all applicable actions are kept in the output.
* Actions are reported in a fixed order (see ``ACTION_ORDER``) so that the
  same input and the same policy always produce the same result.
* The agent never shuts down or modifies a cloud resource.  That is a
  structural guardrail: no action type exists for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.config import FinOpsPolicy, get_policy
from app.models.agent_outputs import (
    ACTION_ORDER,
    ActionType,
    BudgetChangeOutput,
    DecisionOutput,
    EvidenceItem,
    OwnershipOutput,
    RuleEvaluation,
    VarianceOutput,
)
from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext
from app.services.evidence import collect_evidence

AGENT_NAME = "FinOps Decision Agent"

GUARDRAIL_NO_AUTOMATED_ACTION = (
    "G01: This workflow only recommends a review route. It never shuts down, "
    "resizes, stops or otherwise modifies a cloud resource."
)
GUARDRAIL_NO_FINANCIAL_ACTION = (
    "G02: This workflow has no billing or financial-commitment authority."
)


@dataclass(frozen=True)
class RuleInputs:
    """Structured inputs available to each rule."""

    event: CostEvent
    variance: VarianceOutput
    ownership: OwnershipOutput
    budget: BudgetChangeOutput


@dataclass(frozen=True)
class DecisionRule:
    """One deterministic business rule.

    ``evaluate`` returns a reason string when the rule triggers, otherwise
    ``None``.  A reason is produced from actual agent output only.
    """

    rule_id: str
    action: ActionType
    description: str
    evaluate: Callable[[RuleInputs, FinOpsPolicy], str | None]


def _money(value: float, currency: str) -> str:
    return f"{value:,.2f} {currency}"


def _owner_missing(inputs: RuleInputs, policy: FinOpsPolicy) -> str | None:
    if inputs.ownership.owner_found:
        return None
    return (
        f"No owner is recorded for {inputs.event.resource_id}, so no accountable "
        "team can review this cost finding."
    )


def _required_tags_missing(inputs: RuleInputs, policy: FinOpsPolicy) -> str | None:
    if inputs.ownership.required_tags_present:
        return None
    return (
        "Required cost-allocation tags are missing: "
        f"{', '.join(inputs.ownership.missing_tags)}."
    )


def _budget_breach(inputs: RuleInputs, policy: FinOpsPolicy) -> str | None:
    budget = inputs.budget
    if not budget.budget_breached:
        return None
    currency = inputs.event.currency
    return (
        f"Current spend {_money(budget.current_cost, currency)} exceeds the budget "
        f"of {_money(budget.budget_threshold, currency)} by "
        f"{_money(budget.budget_excess, currency)} "
        f"({budget.budget_utilisation_percent:.2f}% of budget)."
    )


def _large_unexplained_variance(
    inputs: RuleInputs, policy: FinOpsPolicy
) -> str | None:
    variance = inputs.variance
    if inputs.budget.planned_change:
        return None
    if variance.direction != "INCREASE" or variance.severity != "HIGH":
        return None
    if abs(variance.percentage_variance) < policy.high_variance_percent:
        return None
    return (
        f"Cost increased {variance.percentage_variance:+.2f}% "
        f"({_money(variance.absolute_variance, inputs.event.currency)}) above "
        "baseline and no approved planned change is recorded. The large-variance "
        f"band starts at {policy.high_variance_percent:.2f}%."
    )


def _moderate_unexplained_variance(
    inputs: RuleInputs, policy: FinOpsPolicy
) -> str | None:
    variance = inputs.variance
    if inputs.budget.planned_change:
        return None
    if variance.direction != "INCREASE" or variance.severity != "MEDIUM":
        return None
    return (
        f"Cost increased {variance.percentage_variance:+.2f}% "
        f"({_money(variance.absolute_variance, inputs.event.currency)}) above "
        "baseline with no approved planned change recorded. The owner should "
        "confirm whether the movement is understood."
    )


def _variance_explained_by_approved_change(
    inputs: RuleInputs, policy: FinOpsPolicy
) -> str | None:
    variance = inputs.variance
    if not inputs.budget.planned_change:
        return None
    if variance.direction != "INCREASE" or variance.severity == "LOW":
        return None
    reference = inputs.budget.change_reference or "no change reference recorded"
    return (
        f"Cost increased {variance.percentage_variance:+.2f}% and an approved "
        f"planned change is recorded ({reference}). A moderate change was "
        "expected, so the owner confirms the outcome instead of investigating "
        "an anomaly."
    )


DECISION_RULES: tuple[DecisionRule, ...] = (
    DecisionRule(
        rule_id="R01_OWNER_MISSING",
        action="TAGGING_FIX",
        description="Resource has no recorded owner.",
        evaluate=_owner_missing,
    ),
    DecisionRule(
        rule_id="R02_REQUIRED_TAGS_MISSING",
        action="TAGGING_FIX",
        description="Resource is missing required cost-allocation tags.",
        evaluate=_required_tags_missing,
    ),
    DecisionRule(
        rule_id="R03_BUDGET_THRESHOLD_BREACH",
        action="BUDGET_ESCALATION",
        description="Current spend exceeds the configured budget threshold.",
        evaluate=_budget_breach,
    ),
    DecisionRule(
        rule_id="R04_LARGE_UNEXPLAINED_VARIANCE",
        action="INVESTIGATE_SPIKE",
        description="Large cost variance with no approved planned change.",
        evaluate=_large_unexplained_variance,
    ),
    DecisionRule(
        rule_id="R05_MODERATE_UNEXPLAINED_VARIANCE",
        action="OWNER_REVIEW",
        description="Moderate cost variance with no approved planned change.",
        evaluate=_moderate_unexplained_variance,
    ),
    DecisionRule(
        rule_id="R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE",
        action="OWNER_REVIEW",
        description="Cost variance is associated with an approved planned change.",
        evaluate=_variance_explained_by_approved_change,
    ),
)

NO_FINDINGS_RULE_ID = "R07_NO_FINDINGS"

PRIORITY_SCORE_BASE = {"LOW": 15, "MEDIUM": 45, "HIGH": 75}
HIGH_PRIORITY_ACTIONS: frozenset[ActionType] = frozenset(
    {"BUDGET_ESCALATION", "INVESTIGATE_SPIKE"}
)
MEDIUM_PRIORITY_ACTIONS: frozenset[ActionType] = frozenset(
    {"TAGGING_FIX", "OWNER_REVIEW"}
)


def _guardrails(policy: FinOpsPolicy) -> list[str]:
    return [
        GUARDRAIL_NO_AUTOMATED_ACTION,
        GUARDRAIL_NO_FINANCIAL_ACTION,
        "Policy allows automated resource shutdown: "
        f"{str(policy.allow_automated_resource_shutdown).lower()} "
        "(enforced as false by the decision engine).",
    ]


def _finalise(
    evaluations: list[RuleEvaluation],
    variance: VarianceOutput | None,
    evidence: list[EvidenceItem],
    policy: FinOpsPolicy,
) -> DecisionOutput:
    """Build the decision output from evaluated rules, keeping every finding."""
    triggered = [evaluation for evaluation in evaluations if evaluation.triggered]

    triggered_actions = {evaluation.action for evaluation in triggered}
    actions: list[ActionType] = [
        action for action in ACTION_ORDER if action in triggered_actions
    ]

    reasons = [
        f"{evaluation.rule_id}: {evaluation.reason}" for evaluation in triggered
    ]

    if not triggered:
        no_findings = RuleEvaluation(
            rule_id=NO_FINDINGS_RULE_ID,
            description="No deterministic rule applies to this cost event.",
            triggered=True,
            action="NO_ACTION",
            reason=(
                "No configured rule was triggered for this valid cost event."
            ),
        )
        evaluations = evaluations + [no_findings]
        triggered = [no_findings]
        actions = ["NO_ACTION"]
        reasons = [f"{NO_FINDINGS_RULE_ID}: {no_findings.reason}"]

    if any(action in HIGH_PRIORITY_ACTIONS for action in actions):
        priority = "HIGH"
    elif any(action in MEDIUM_PRIORITY_ACTIONS for action in actions):
        priority = "MEDIUM"
    else:
        priority = "LOW"

    base = PRIORITY_SCORE_BASE[variance.severity] if variance else 0
    score = min(100, base + 10 * (len(actions) - 1))

    return DecisionOutput(
        decision_status="RECOMMENDED",
        is_actionable=True,
        actions=actions,
        triggered_rules=[evaluation.rule_id for evaluation in triggered],
        reasons=reasons,
        evidence=evidence,
        rule_evaluations=evaluations,
        priority=priority,  # type: ignore[arg-type]
        score=score,
        guardrails=_guardrails(policy),
        automated_shutdown=False,
    )


def run_finops_decision(
    context: WorkflowContext, policy: FinOpsPolicy | None = None
) -> DecisionOutput:
    """Evaluate every rule and return all applicable recommendations."""
    policy = policy or get_policy()
    evidence = collect_evidence(context)

    validation = context.validation_result
    if validation is None or not validation.is_valid:
        errors = validation.errors if validation is not None else []
        reasons = (
            [f"R00_INPUT_VALIDATION_FAILED: {message}" for message in errors]
            or ["R00_INPUT_VALIDATION_FAILED: the input was not validated."]
        )
        return DecisionOutput(
            decision_status="INVALID_INPUT",
            is_actionable=False,
            actions=[],
            triggered_rules=["R00_INPUT_VALIDATION_FAILED"],
            reasons=reasons,
            evidence=evidence,
            rule_evaluations=[],
            priority="LOW",
            score=0,
            guardrails=_guardrails(policy),
            automated_shutdown=False,
        )

    missing_outputs = [
        name
        for name, value in (
            ("validated_event", context.validated_event),
            ("variance_metrics", context.variance_metrics),
            ("ownership_status", context.ownership_status),
            ("budget_flags", context.budget_flags),
        )
        if value is None
    ]
    if missing_outputs:
        return DecisionOutput(
            decision_status="INCOMPLETE",
            is_actionable=False,
            actions=[],
            triggered_rules=["R90_WORKFLOW_INCOMPLETE"],
            reasons=[
                "R90_WORKFLOW_INCOMPLETE: missing agent output(s): "
                + ", ".join(missing_outputs)
                + ". No recommendation is produced from an incomplete workflow."
            ],
            evidence=evidence,
            rule_evaluations=[],
            priority="LOW",
            score=0,
            guardrails=_guardrails(policy),
            automated_shutdown=False,
        )

    inputs = RuleInputs(
        event=context.validated_event,  # type: ignore[arg-type]
        variance=context.variance_metrics,  # type: ignore[arg-type]
        ownership=context.ownership_status,  # type: ignore[arg-type]
        budget=context.budget_flags,  # type: ignore[arg-type]
    )

    evaluations: list[RuleEvaluation] = []
    for rule in DECISION_RULES:  # every rule runs, nothing short-circuits
        reason = rule.evaluate(inputs, policy)
        evaluations.append(
            RuleEvaluation(
                rule_id=rule.rule_id,
                description=rule.description,
                triggered=reason is not None,
                action=rule.action,
                reason=reason or "",
            )
        )

    return _finalise(evaluations, inputs.variance, evidence, policy)
