"""FastAPI routes for AA014.

The HTTP layer only adapts requests and responses. Sequencing lives in
``app.services.workflow_orchestrator``; business logic lives in the agents.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.config import FinOpsPolicy, get_policy
from app.models.audit import AuditRecord
from app.models.catalog import AnomalyRecord, ScenarioSummary, WorkflowSummary
from app.models.cost_event import CostEvent
from app.models.workflow_context import WorkflowContext
from app.services.sample_data import ANOMALIES, SCENARIOS, get_anomaly
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE
from app.services.workflow_orchestrator import run_scenario, run_workflow, summarise

router = APIRouter(prefix="/api", tags=["AA014"])


@router.get("/policy", response_model=FinOpsPolicy, summary="Active deterministic policy")
def read_policy() -> FinOpsPolicy:
    return get_policy()


@router.get(
    "/anomalies",
    response_model=list[AnomalyRecord],
    summary="Seeded cloud cost anomalies under review",
)
def list_anomalies() -> list[AnomalyRecord]:
    return ANOMALIES


@router.get(
    "/anomalies/{resource_id}",
    response_model=AnomalyRecord,
    summary="One seeded anomaly with historical spend",
)
def read_anomaly(resource_id: str) -> AnomalyRecord:
    anomaly = get_anomaly(resource_id)
    if anomaly is None:
        raise HTTPException(status_code=404, detail=f"Unknown resource {resource_id}")
    return anomaly


@router.get(
    "/scenarios",
    response_model=list[ScenarioSummary],
    summary="Reproducible sample scenarios",
)
def list_scenarios() -> list[ScenarioSummary]:
    return list(SCENARIOS.values())


@router.post(
    "/scenarios/{scenario_id}/run",
    response_model=WorkflowContext,
    status_code=status.HTTP_201_CREATED,
    summary="Run one sample scenario through the full workflow",
)
def run_sample_scenario(scenario_id: str) -> WorkflowContext:
    context = run_scenario(scenario_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"Unknown scenario {scenario_id}")
    return context


@router.post(
    "/workflows",
    response_model=WorkflowContext,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a cost event and run the full workflow",
)
def create_workflow(event: CostEvent) -> WorkflowContext:
    return run_workflow(event)


@router.get(
    "/workflows",
    response_model=list[WorkflowSummary],
    summary="Recent workflows (in-memory)",
)
def list_workflows() -> list[WorkflowSummary]:
    return [summarise(context) for context in WORKFLOW_STORE.list()]


@router.get(
    "/workflows/{workflow_id}",
    response_model=WorkflowContext,
    summary="One complete workflow context",
)
def read_workflow(workflow_id: str) -> WorkflowContext:
    context = WORKFLOW_STORE.get(workflow_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"Unknown workflow {workflow_id}")
    return context


@router.get("/audit", response_model=list[AuditRecord], summary="Audit trail (in-memory)")
def list_audit_records() -> list[AuditRecord]:
    return AUDIT_STORE.list()


@router.get(
    "/audit/{audit_id}",
    response_model=AuditRecord,
    summary="One audit record",
)
def read_audit_record(audit_id: str) -> AuditRecord:
    record = AUDIT_STORE.get(audit_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Unknown audit record {audit_id}")
    return record
