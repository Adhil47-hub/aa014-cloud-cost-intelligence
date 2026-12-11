from app.services.audit_service import build_audit_record
from app.services.sample_data import SCENARIO_A, SCENARIO_D
from app.services.stores import AUDIT_STORE, WORKFLOW_STORE
from app.services.workflow_orchestrator import run_workflow


def test_audit_record_has_all_required_fields(policy):
    context = run_workflow(SCENARIO_D.event, policy=policy)
    record = AUDIT_STORE.get(context.audit_reference)

    assert record is not None
    assert record.workflow_id == context.workflow_id
    assert record.input_reference["cost_event"]["resource_id"] == "res-legacy-report-02"
    assert len(record.input_hash) == 64
    assert record.executed_at is not None
    assert record.agent_sequence == [
        "Cost Intake Agent",
        "Variance Agent",
        "Ownership & Tagging Agent",
        "Budget & Change Agent",
        "FinOps Decision Agent",
    ]
    assert set(record.agent_outputs) == set(record.agent_sequence)
    assert record.triggered_rules == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert record.final_actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert record.explanation_summary
    assert record.errors == []
    assert record.fallback_status == "NONE"
    assert record.status == "COMPLETED"
    assert record.policy["high_variance_percent"] == 50.0


def test_audit_hash_is_stable_and_input_specific(policy):
    context = run_workflow(SCENARIO_A.event, policy=policy)

    first = build_audit_record(context, policy)
    second = build_audit_record(context, policy)
    assert first.input_hash == second.input_hash

    other = run_workflow(SCENARIO_D.event, policy=policy)
    assert build_audit_record(other, policy).input_hash != first.input_hash


def test_audit_store_lists_newest_first(policy):
    first = run_workflow(SCENARIO_A.event, policy=policy)
    second = run_workflow(SCENARIO_D.event, policy=policy)

    records = AUDIT_STORE.list()
    assert [record.workflow_id for record in records] == [
        second.workflow_id,
        first.workflow_id,
    ]


def test_audit_store_is_bounded_and_clearable(policy):
    context = run_workflow(SCENARIO_A.event, policy=policy)
    assert AUDIT_STORE.get(context.audit_reference) is not None

    AUDIT_STORE.clear()
    WORKFLOW_STORE.clear()

    assert AUDIT_STORE.list() == []
    assert WORKFLOW_STORE.list() == []
