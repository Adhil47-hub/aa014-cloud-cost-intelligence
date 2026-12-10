
from datetime import date
from pydantic import BaseModel, Field


class CostEvent(BaseModel):
    resource_id: str
    resource_name: str
    resource_type: str

    cost_period_start: date
    cost_period_end: date

    current_cost: float = Field(ge=0)
    baseline_cost: float = Field(ge=0)
    budget_threshold: float = Field(gt=0)

    owner: str | None = None
    tags: dict[str, str] = {}

    planned_change: bool = False
