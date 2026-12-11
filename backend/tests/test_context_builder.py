from app.services.context_builder import build_context


def test_context_starts_empty(event):
    context = build_context(event)

    assert context.workflow_id.startswith("WF-")
    assert context.status == "PENDING"
    assert context.cost_event == event
    assert context.validated_event is None
    assert context.validation_result is None
    assert context.variance_metrics is None
    assert context.ownership_status is None
    assert context.budget_flags is None
    assert context.final_recommendation is None
    assert context.audit_reference is None
    assert context.agent_outputs == []
    assert context.errors == []


def test_workflow_ids_are_unique(event):
    ids = {build_context(event).workflow_id for _ in range(50)}
    assert len(ids) == 50


def test_scenario_id_and_workflow_id_can_be_supplied(event):
    context = build_context(event, scenario_id="A_TEST", workflow_id="WF-FIXED")

    assert context.scenario_id == "A_TEST"
    assert context.workflow_id == "WF-FIXED"
