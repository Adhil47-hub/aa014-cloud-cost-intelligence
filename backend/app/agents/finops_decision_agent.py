from app.models.agent_outputs import (
    ValidationOutput,
    VarianceOutput,
    OwnershipOutput,
    BudgetChangeOutput,
    DecisionOutput,
)


def run_finops_decision(
    validation: ValidationOutput,
    variance: VarianceOutput,
    ownership: OwnershipOutput,
    budget_change: BudgetChangeOutput,
) -> DecisionOutput:

    triggered_rules = []
    actions = []
    reasons = []

    # Rule 1: Input validation
    if not validation.is_valid:
        triggered_rules.append("INPUT_VALIDATION_FAILED")
        reasons.extend(validation.errors)

    # Rule 2: Ownership and tagging
    if not ownership.owner_found or not ownership.required_tags_present:
        triggered_rules.append("TAGGING_FIX")
        actions.append("TAGGING_FIX")
        reasons.append(
            "Resource ownership or required tags are missing."
        )

    # Rule 3: Budget threshold
    if budget_change.budget_breached:
        triggered_rules.append("BUDGET_ESCALATION")
        actions.append("BUDGET_ESCALATION")
        reasons.append(
            "Current spend exceeds the configured budget threshold."
        )

    # Rule 4: Unexplained high variance
    if variance.severity == "HIGH" and not budget_change.planned_change:
        triggered_rules.append("INVESTIGATE_SPIKE")
        actions.append("INVESTIGATE_SPIKE")
        reasons.append(
            "High cost variance has no recorded planned change."
        )

    # Rule 5: Planned change
    if budget_change.planned_change:
        triggered_rules.append("PLANNED_CHANGE")
        actions.append("OWNER_REVIEW")
        reasons.append(
            "Cost variation is associated with a planned change."
        )

    # No findings requiring action
    if not actions and validation.is_valid:
        actions.append("NO_ACTION")
        reasons.append(
            "No configured decision rule requires further action."
        )

    return DecisionOutput(
        actions=actions,
        triggered_rules=triggered_rules,
        reasons=reasons,
    )