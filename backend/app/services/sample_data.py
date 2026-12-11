"""Seeded sample data for AA014.

All values are synthetic and reproducible. They cover the three scenarios
required by the Product Bible (expected growth, unexplained spike, budget
breach) plus a simultaneous-findings case and a no-action case.

Cost period for every sample: 2026-11-01 to 2026-11-30 (30 days).
"""

from __future__ import annotations

from datetime import date

from app.models.catalog import AnomalyRecord, MonthlySpend, ScenarioSummary
from app.models.cost_event import CostEvent

PERIOD_START = date(2026, 11, 1)
PERIOD_END = date(2026, 11, 30)

FULL_TAGS = {
    "environment": "production",
    "team": "platform-engineering",
    "cost_center": "CC-101",
}


def _event(
    *,
    resource_id: str,
    resource_name: str,
    resource_type: str,
    baseline_cost: float,
    current_cost: float,
    budget_threshold: float,
    owner: str | None,
    tags: dict[str, str],
    planned_change: bool = False,
    change_reference: str | None = None,
    change_note: str | None = None,
    subscription_id: str = "sub-aa014-demo",
) -> CostEvent:
    return CostEvent(
        resource_id=resource_id,
        resource_name=resource_name,
        resource_type=resource_type,
        subscription_id=subscription_id,
        currency="USD",
        cost_period_start=PERIOD_START,
        cost_period_end=PERIOD_END,
        baseline_cost=baseline_cost,
        current_cost=current_cost,
        budget_threshold=budget_threshold,
        owner=owner,
        tags=tags,
        planned_change=planned_change,
        change_reference=change_reference,
        change_note=change_note,
    )


# --- Scenario A: expected growth -------------------------------------------
SCENARIO_A = ScenarioSummary(
    scenario_id="A_EXPECTED_GROWTH",
    name="Scenario A - Expected growth",
    description=(
        "Moderate cost increase (20%) covered by an approved planned change. "
        "The owner confirms the outcome instead of investigating a spike."
    ),
    expected_actions=["OWNER_REVIEW"],
    event=_event(
        resource_id="res-prod-api-01",
        resource_name="prod-api-cluster",
        resource_type="Compute",
        baseline_cost=100_000,
        current_cost=120_000,
        budget_threshold=200_000,
        owner="platform-team",
        tags=dict(FULL_TAGS),
        planned_change=True,
        change_reference="CHG-1042",
        change_note="Approved scale-up of the API cluster for the seasonal peak.",
    ),
)

# --- Scenario B: unexplained spike -----------------------------------------
SCENARIO_B = ScenarioSummary(
    scenario_id="B_UNEXPLAINED_SPIKE",
    name="Scenario B - Unexplained spike",
    description=(
        "Large cost increase (80%) with no approved planned change. The case "
        "needs an owned investigation, not only a budget note."
    ),
    expected_actions=["INVESTIGATE_SPIKE"],
    event=_event(
        resource_id="res-data-lake-07",
        resource_name="data-lake-storage",
        resource_type="Storage",
        baseline_cost=60_000,
        current_cost=108_000,
        budget_threshold=200_000,
        owner="data-platform",
        tags={
            "environment": "production",
            "team": "data-platform",
            "cost_center": "CC-204",
        },
    ),
)

# --- Scenario C: budget breach ---------------------------------------------
SCENARIO_C = ScenarioSummary(
    scenario_id="C_BUDGET_BREACH",
    name="Scenario C - Budget breach",
    description=(
        "Spend crosses the configured budget threshold. Variance is small and "
        "an approved change is recorded, so the finding is the budget breach."
    ),
    expected_actions=["BUDGET_ESCALATION"],
    event=_event(
        resource_id="res-batch-etl-03",
        resource_name="batch-etl-workers",
        resource_type="Compute",
        baseline_cost=80_000,
        current_cost=92_000,
        budget_threshold=90_000,
        owner="batch-engineering",
        tags={
            "environment": "production",
            "team": "batch-engineering",
            "cost_center": "CC-310",
        },
        planned_change=True,
        change_reference="CHG-1055",
        change_note="Approved extension of the nightly batch window.",
    ),
)

# --- Scenario D: simultaneous findings -------------------------------------
SCENARIO_D = ScenarioSummary(
    scenario_id="D_SIMULTANEOUS_FINDINGS",
    name="Scenario D - Missing tags, budget breach and unresolved spike",
    description=(
        "One resource has no owner, misses required tags, breaches its budget "
        "and has a large unexplained increase. Every applicable recommendation "
        "must be returned."
    ),
    expected_actions=["TAGGING_FIX", "BUDGET_ESCALATION", "INVESTIGATE_SPIKE"],
    event=_event(
        resource_id="res-legacy-report-02",
        resource_name="legacy-reporting-vm",
        resource_type="Compute",
        baseline_cost=20_000,
        current_cost=46_000,
        budget_threshold=30_000,
        owner=None,
        tags={"environment": "production"},
    ),
)

# --- Scenario E: no action -------------------------------------------------
SCENARIO_E = ScenarioSummary(
    scenario_id="E_NO_ACTION",
    name="Scenario E - No action",
    description=(
        "Small variance, complete ownership metadata, spend within budget and "
        "no findings. The only correct recommendation is NO_ACTION."
    ),
    expected_actions=["NO_ACTION"],
    event=_event(
        resource_id="res-cache-redis-05",
        resource_name="session-cache",
        resource_type="Database",
        baseline_cost=15_000,
        current_cost=15_400,
        budget_threshold=25_000,
        owner="app-platform",
        tags={
            "environment": "production",
            "team": "app-platform",
            "cost_center": "CC-118",
        },
    ),
)

# --- Scenario F: moderate unexplained growth -------------------------------
SCENARIO_F = ScenarioSummary(
    scenario_id="F_MODERATE_UNEXPLAINED",
    name="Scenario F - Moderate unexplained growth",
    description=(
        "A 37.5% increase without a recorded planned change. The owner must "
        "confirm whether the movement is understood."
    ),
    expected_actions=["OWNER_REVIEW"],
    event=_event(
        resource_id="res-ml-train-09",
        resource_name="ml-training-gpu",
        resource_type="Compute",
        baseline_cost=40_000,
        current_cost=55_000,
        budget_threshold=100_000,
        owner="ml-platform",
        tags={
            "environment": "staging",
            "team": "ml-platform",
            "cost_center": "CC-402",
        },
    ),
)

SCENARIOS: dict[str, ScenarioSummary] = {
    scenario.scenario_id: scenario
    for scenario in (
        SCENARIO_A,
        SCENARIO_B,
        SCENARIO_C,
        SCENARIO_D,
        SCENARIO_E,
        SCENARIO_F,
    )
}

_HISTORY: dict[str, list[tuple[str, float]]] = {
    "res-prod-api-01": [
        ("2026-06", 97_000),
        ("2026-07", 96_000),
        ("2026-08", 99_000),
        ("2026-09", 101_000),
        ("2026-10", 100_000),
    ],
    "res-data-lake-07": [
        ("2026-06", 62_000),
        ("2026-07", 59_000),
        ("2026-08", 61_000),
        ("2026-09", 60_000),
        ("2026-10", 60_000),
    ],
    "res-batch-etl-03": [
        ("2026-06", 79_000),
        ("2026-07", 81_000),
        ("2026-08", 80_000),
        ("2026-09", 80_500),
        ("2026-10", 80_000),
    ],
    "res-legacy-report-02": [
        ("2026-06", 21_000),
        ("2026-07", 19_500),
        ("2026-08", 20_000),
        ("2026-09", 20_500),
        ("2026-10", 20_000),
    ],
    "res-cache-redis-05": [
        ("2026-06", 15_200),
        ("2026-07", 14_800),
        ("2026-08", 15_100),
        ("2026-09", 14_900),
        ("2026-10", 15_000),
    ],
    "res-ml-train-09": [
        ("2026-06", 39_000),
        ("2026-07", 40_500),
        ("2026-08", 40_000),
        ("2026-09", 39_500),
        ("2026-10", 40_000),
    ],
}


def _anomaly(scenario: ScenarioSummary) -> AnomalyRecord:
    event = scenario.event
    return AnomalyRecord(
        resource_id=event.resource_id,
        resource_name=event.resource_name,
        resource_type=event.resource_type,
        scenario_id=scenario.scenario_id,
        description=scenario.description,
        history=[
            MonthlySpend(month=month, cost=cost)
            for month, cost in _HISTORY.get(event.resource_id, [])
        ],
        event=event,
        expected_actions=list(scenario.expected_actions),
    )


ANOMALIES: list[AnomalyRecord] = [
    _anomaly(SCENARIO_A),
    _anomaly(SCENARIO_B),
    _anomaly(SCENARIO_C),
    _anomaly(SCENARIO_D),
    _anomaly(SCENARIO_E),
    _anomaly(SCENARIO_F),
]


def get_anomaly(resource_id: str) -> AnomalyRecord | None:
    for anomaly in ANOMALIES:
        if anomaly.resource_id == resource_id:
            return anomaly
    return None


def get_scenario(scenario_id: str) -> ScenarioSummary | None:
    return SCENARIOS.get(scenario_id)
