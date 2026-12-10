from app.models.agent_outputs import (
    ValidationOutput,
    VarianceOutput,
    OwnershipOutput,
    BudgetChangeOutput,
)

from app.agents.finops_decision_agent import run_finops_decision


validation = ValidationOutput(
    is_valid=True,
    errors=[]
)

variance = VarianceOutput(
    absolute_variance=60000,
    percentage_variance=60,
    severity="HIGH"
)

ownership = OwnershipOutput(
    owner_found=False,
    required_tags_present=False,
    missing_tags=["team"]
)

budget_change = BudgetChangeOutput(
    budget_breached=True,
    planned_change=False,
    budget_excess=50000
)

result = run_finops_decision(
    validation,
    variance,
    ownership,
    budget_change
)

print(result.model_dump())