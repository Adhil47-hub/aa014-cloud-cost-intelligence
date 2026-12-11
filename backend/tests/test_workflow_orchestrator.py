import app.services.workflow_orchestrator as orchestrator
from app.services.sample_data import SCENARIO_A, SCENARIO_D
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE
from app.services.workflow_orchestrator import (
    run_scenario,
    run_workflow,
    summarise,
)


def test_complete_workflow_runs_all_agents(policy):
    context = run_workflow(SCENARIO_A.event, policy=policy)

    assert context.status == "COMPLETED"
    assert context.agent_outputs[0].agent == "Cost Intake Agent"
    assert [trace.agent for trace in context.agent_outputs] == [
        "Cost Intake Agent",
        "Variance Agent",
        "Ownership & Tagging Agent",
        "Budget & Change Agent",
        "FinOps Decision Agent",
    ]
    assert [trace.step for trace in context.agent_outputs] == [1, 2, 3, 4, 5]
    assert all(
        trace.status == "COMPLETED" for trace in context.agent_outputs
    )
    assert context.validated_event is not None
    assert context.variance_metrics is not None
    assert context.ownership_status is not None
    assert context.budget_flags is not None
    assert context.change_context["change_reference"] == "CHG-1042"


def test_workflow_generates_explanation_and_audit(policy):
    context = run_workflow(SCENARIO_A.event, policy=policy)

    assert context.explanation is not None
    assert "res-prod-api-01" in context.explanation.headline
    assert context.explanation.evidence
    assert context.audit_reference == f"AUD-{context.workflow_id}"
    assert AUDIT_STORE.get(context.audit_reference) is not None
    assert WORKFLOW_STORE.get(context.workflow_id) is not None
    assert context.completed_at is not None


def test_invalid_input_stops_after_intake(policy, make_event):
    context = run_workflow(make_event(baseline_cost=0), policy=policy)

    assert context.status == "INVALID_INPUT"
    assert len(context.agent_outputs) == 2  # intake + decision agent
    assert context.agent_outputs[0].status == "COMPLETED"
    assert context.variance_metrics is None
    assert context.final_recommendation is not None
    assert context.final_recommendation.decision_status == "INVALID_INPUT"
    assert context.audit_reference is not None
    record = AUDIT_STORE.get(context.audit_reference)
    assert record is not None
    assert record.fallback_status == "INPUT_REJECTED"


def test_agent_failure_is_recorded(policy, make_event, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated variance failure")

    monkeypatch.setattr(orchestrator, "run_variance_analysis", boom)
    context = run_workflow(make_event(), policy=policy)

    assert context.status == "FAILED"
    assert any("Variance Agent failed" in error for error in context.errors)
    failed = [trace for trace in context.agent_outputs if trace.status == "FAILED"]
    assert len(failed) == 1
    assert context.final_recommendation is not None
    assert context.final_recommendation.decision_status == "INCOMPLETE"
    record = AUDIT_STORE.get(context.audit_reference)
    assert record is not None
    assert record.fallback_status == "AGENT_FAILURE"


def test_orchestration_is_deterministic(policy):
    first = run_workflow(SCENARIO_D.event, policy=policy)
    second = run_workflow(SCENARIO_D.event, policy=policy)

    assert first.final_recommendation is not None
    assert second.final_recommendation is not None
    assert first.final_recommendation.model_dump() == second.final_recommendation.model_dump()
    assert first.workflow_id != second.workflow_id


def test_run_scenario_uses_seeded_data(policy):
    context = run_scenario("B_UNEXPLAINED_SPIKE", policy=policy)

    assert context is not None
    assert context.scenario_id == "B_UNEXPLAINED_SPIKE"
    assert context.final_recommendation is not None
    assert context.final_recommendation.actions == ["INVESTIGATE_SPIKE"]


def test_run_unknown_scenario_returns_none():
    assert run_scenario("DOES_NOT_EXIST") is None


def test_summary_view(policy):
    context = run_workflow(SCENARIO_D.event, policy=policy)
    summary = summarise(context)

    assert summary.workflow_id == context.workflow_id
    assert summary.status == "COMPLETED"
    assert summary.actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert summary.audit_reference == context.audit_reference
