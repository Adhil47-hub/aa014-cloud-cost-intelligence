"""Phase 2.2 tests: deterministic LangGraph conditional routing.

Routing happens after the FinOps Decision Agent. These tests prove that the
graph selects the expected route, runs the matching route node, converges on
the shared explanation/audit node, and keeps the Phase 1/2.1 business output.
"""

from __future__ import annotations

import logging

import pytest

import app.services.workflow_graph as workflow_graph
from app.services.sample_data import (
    SCENARIO_A,
    SCENARIO_B,
    SCENARIO_C,
    SCENARIO_D,
    SCENARIOS,
)
from app.services.stores import AuditStore, WorkflowStore
from app.services.workflow_graph import (
    CONDITION_BUDGET_BREACH,
    CONDITION_INPUT_REJECTED,
    CONDITION_LARGE_UNEXPLAINED,
    CONDITION_NORMAL_REVIEW,
    CONDITION_TAG_GAP,
    CONDITION_WORKFLOW_INCOMPLETE,
    NODE_EXPLANATION_AUDIT,
    ROUTE_ESCALATION_PATH,
    ROUTE_INPUT_REJECTED,
    ROUTE_INVESTIGATION_PATH,
    ROUTE_NORMAL_REVIEW_PATH,
    ROUTE_TAGGING_PATH,
    ROUTE_WORKFLOW_INCOMPLETE,
    SHARED_NODE_SEQUENCE,
    evaluate_route,
    route_after_decision,
    run_workflow_graph,
)
from app.services.workflow_orchestrator import run_scenario, run_workflow

FIVE_AGENTS = [
    "Cost Intake Agent",
    "Variance Agent",
    "Ownership & Tagging Agent",
    "Budget & Change Agent",
    "FinOps Decision Agent",
]

SHARED = list(SHARED_NODE_SEQUENCE)


def _isolated():
    return WorkflowStore(), AuditStore()


def _run_scenario_isolated(scenario_id: str, policy):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        {
            "A_EXPECTED_GROWTH": SCENARIO_A,
            "B_UNEXPLAINED_SPIKE": SCENARIO_B,
            "C_BUDGET_BREACH": SCENARIO_C,
            "D_SIMULTANEOUS_FINDINGS": SCENARIO_D,
        }[scenario_id].event,
        policy=policy,
        scenario_id=scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    return state, workflow_store, audit_store


def _traced_nodes(state) -> list[str]:
    return [entry["node"] for entry in state["graph_trace"]]


# --- Test A: normal path ---------------------------------------------------


def test_scenario_a_normal_path_routes_to_normal_review(policy):
    state, workflow_store, audit_store = _run_scenario_isolated(
        "A_EXPECTED_GROWTH", policy
    )

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        "route_normal_review",
        NODE_EXPLANATION_AUDIT,
    ]
    assert all(entry["status"] == "COMPLETED" for entry in state["graph_trace"])

    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert selection["destination"] == "route_normal_review"
    assert "approved planned change" in selection["reason"]
    assert "CHG-1042" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.decision_status == "RECOMMENDED"
    assert decision.actions == ["OWNER_REVIEW"]
    assert decision.triggered_rules == ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"]
    assert decision.priority == "MEDIUM"
    assert decision.score == 45
    assert len(decision.evidence) == 9

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == "1 recommendation for res-prod-api-01: OWNER_REVIEW."
    assert explanation.evidence
    assert explanation.rule_reasons == decision.reasons

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.agent_sequence == FIVE_AGENTS
    assert record.final_actions == ["OWNER_REVIEW"]
    assert record.triggered_rules == ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"]
    assert record.fallback_status == "NONE"
    assert workflow_store.get(state["workflow_id"]) is not None

    # Route nodes are not business agents.
    assert [trace.agent for trace in state["agent_outputs"]] == FIVE_AGENTS
    assert [trace.step for trace in state["agent_outputs"]] == [1, 2, 3, 4, 5]


# --- Test B: meaningful alternate path (investigation) ---------------------


def test_scenario_b_alternate_investigation_path(policy):
    state, _, audit_store = _run_scenario_isolated("B_UNEXPLAINED_SPIKE", policy)

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        "route_investigation",
        NODE_EXPLANATION_AUDIT,
    ]
    assert all(entry["status"] == "COMPLETED" for entry in state["graph_trace"])

    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_LARGE_UNEXPLAINED
    assert selection["route"] == ROUTE_INVESTIGATION_PATH
    assert selection["destination"] == "route_investigation"
    assert "INVESTIGATE_SPIKE" in selection["reason"]
    assert "+80.00%" in selection["reason"]
    assert "no approved planned change" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == ["INVESTIGATE_SPIKE"]
    assert decision.triggered_rules == ["R04_LARGE_UNEXPLAINED_VARIANCE"]
    assert decision.priority == "HIGH"
    assert decision.score == 75
    assert len(decision.evidence) == 9

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == (
        "1 recommendation for res-data-lake-07: INVESTIGATE_SPIKE."
    )
    assert explanation.evidence

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == ["INVESTIGATE_SPIKE"]
    assert record.fallback_status == "NONE"


# --- Test C: additional scenario (escalation) ------------------------------


def test_scenario_c_escalation_path(policy):
    state, _, audit_store = _run_scenario_isolated("C_BUDGET_BREACH", policy)

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        "route_escalation",
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_BUDGET_BREACH
    assert selection["route"] == ROUTE_ESCALATION_PATH
    assert selection["destination"] == "route_escalation"
    assert "92,000.00 USD" in selection["reason"]
    assert "90,000.00 USD" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == ["BUDGET_ESCALATION"]
    assert decision.triggered_rules == ["R03_BUDGET_THRESHOLD_BREACH"]
    assert decision.priority == "HIGH"
    assert decision.score == 15
    assert len(decision.evidence) == 9

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == (
        "1 recommendation for res-batch-etl-03: BUDGET_ESCALATION."
    )
    assert explanation.evidence

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == ["BUDGET_ESCALATION"]
    assert record.fallback_status == "NONE"


# --- Simultaneous findings stay intact -------------------------------------


def test_scenario_d_simultaneous_findings_keep_all_actions_and_use_tagging_route(
    policy,
):
    state, _, audit_store = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)

    assert _traced_nodes(state) == [*SHARED, "route_tagging", NODE_EXPLANATION_AUDIT]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_TAG_GAP
    assert selection["route"] == ROUTE_TAGGING_PATH
    assert selection["reason"] == (
        "Decision action TAGGING_FIX applies: missing owner, tag:team, "
        "tag:cost_center."
    )

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert decision.triggered_rules == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert decision.priority == "HIGH"
    assert decision.score == 95

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == (
        "3 recommendations for res-legacy-report-02: "
        "TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE."
    )

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert record.fallback_status == "NONE"


@pytest.mark.parametrize(
    ("scenario_id", "expected_rule", "expected_action"),
    [
        ("E_NO_ACTION", "R07_NO_FINDINGS", "NO_ACTION"),
        ("F_MODERATE_UNEXPLAINED", "R05_MODERATE_UNEXPLAINED_VARIANCE", "OWNER_REVIEW"),
    ],
)
def test_no_action_and_moderate_growth_use_normal_review_path(
    policy, scenario_id, expected_rule, expected_action
):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        SCENARIOS[scenario_id].event,
        policy=policy,
        scenario_id=scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert _traced_nodes(state) == [
        *SHARED,
        "route_normal_review",
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == [expected_action]
    assert decision.triggered_rules == [expected_rule]
    assert state["explanation"] is not None
    assert audit_store.get(state["audit_reference"]) is not None


# --- Invalid input and incomplete workflow routes --------------------------


def test_invalid_input_routes_to_input_rejected(policy, make_event):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        make_event(baseline_cost=0),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert state["status"] == "INVALID_INPUT"
    assert _traced_nodes(state) == [
        *SHARED,
        "route_input_rejected",
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_INPUT_REJECTED
    assert selection["route"] == ROUTE_INPUT_REJECTED
    assert "INVALID_INPUT" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.decision_status == "INVALID_INPUT"
    assert decision.actions == []

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == (
        "Input rejected by the Cost Intake Agent. "
        "No review recommendation was produced."
    )
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.fallback_status == "INPUT_REJECTED"
    assert workflow_store.get(state["workflow_id"]) is not None


def test_domain_agent_failure_routes_to_workflow_incomplete(
    policy, make_event, monkeypatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated variance failure")

    monkeypatch.setattr(workflow_graph, "run_variance_analysis", boom)
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        make_event(),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert state["status"] == "FAILED"
    assert _traced_nodes(state) == [
        *SHARED,
        "route_workflow_incomplete",
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["route"] == ROUTE_WORKFLOW_INCOMPLETE
    assert "missing output(s): variance_metrics" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.decision_status == "INCOMPLETE"
    assert decision.actions == []
    assert state["explanation"] is not None
    assert any("Variance Agent failed" in error for error in state["errors"])

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.fallback_status == "AGENT_FAILURE"
    assert record.errors == state["errors"]
    assert workflow_store.get(state["workflow_id"]) is not None


def test_decision_agent_failure_still_routes_and_finalizes(
    policy, make_event, monkeypatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated decision failure")

    monkeypatch.setattr(workflow_graph, "run_finops_decision", boom)
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        make_event(),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert _traced_nodes(state) == [
        *SHARED,
        "route_workflow_incomplete",
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["route"] == ROUTE_WORKFLOW_INCOMPLETE
    assert "produced no output" in selection["reason"]
    assert state["final_recommendation"] is None
    assert state["explanation"] is not None
    assert state["explanation"].headline == (
        "No recommendation is available for this workflow."
    )
    assert any("FinOps Decision Agent failed" in error for error in state["errors"])
    assert audit_store.get(state["audit_reference"]) is not None
    assert workflow_store.get(state["workflow_id"]) is not None


# --- Routing function tests and boundary conditions ------------------------


def test_evaluate_route_and_router_agree_on_precedence(policy):
    state, _, _ = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)
    decision = state["final_recommendation"]
    assert decision is not None

    # Budget escalation and spike together: escalation path wins by the fixed
    # route precedence, but both actions stay in the decision.
    budget_and_spike = decision.model_copy(
        update={"actions": ["BUDGET_ESCALATION", "INVESTIGATE_SPIKE"]}
    )
    state["final_recommendation"] = budget_and_spike
    assert evaluate_route(state)["route"] == ROUTE_ESCALATION_PATH
    assert evaluate_route(state)["condition"] == CONDITION_BUDGET_BREACH
    assert route_after_decision(state) == "route_escalation"

    # Tag gap with budget breach and spike: tagging path wins.
    state["final_recommendation"] = decision.model_copy(
        update={
            "actions": ["TAGGING_FIX", "BUDGET_ESCALATION", "INVESTIGATE_SPIKE"]
        }
    )
    assert evaluate_route(state)["route"] == ROUTE_TAGGING_PATH
    assert route_after_decision(state) == "route_tagging"
    assert state["final_recommendation"].actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]

    # Owner review without an approved change: normal review path.
    state["final_recommendation"] = decision.model_copy(
        update={"actions": ["OWNER_REVIEW"]}
    )
    assert evaluate_route(state)["condition"] == CONDITION_NORMAL_REVIEW
    assert "moderate variance" in evaluate_route(state)["reason"]
    assert route_after_decision(state) == "route_normal_review"

    # No action: normal review path.
    state["final_recommendation"] = decision.model_copy(
        update={"actions": ["NO_ACTION"]}
    )
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert "NO_ACTION" in selection["reason"]

    # Missing decision output: incomplete workflow route.
    state["final_recommendation"] = None
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["destination"] == "route_workflow_incomplete"


def test_planned_change_owner_review_reason_is_grounded(policy):
    state, _, _ = _run_scenario_isolated("A_EXPECTED_GROWTH", policy)
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert "OWNER_REVIEW" in selection["reason"]
    assert "CHG-1042" in selection["reason"]


def test_route_boundary_large_variance_band(policy, make_event):
    workflow_store, audit_store = _isolated()
    at_high_band = run_workflow_graph(
        make_event(
            baseline_cost=10_000,
            current_cost=15_000,
            budget_threshold=20_000,
        ),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert at_high_band["route_selection"]["route"] == ROUTE_INVESTIGATION_PATH
    assert at_high_band["final_recommendation"].actions == ["INVESTIGATE_SPIKE"]

    workflow_store, audit_store = _isolated()
    below_high_band = run_workflow_graph(
        make_event(
            baseline_cost=10_000,
            current_cost=14_900,
            budget_threshold=20_000,
        ),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert below_high_band["route_selection"]["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert below_high_band["route_selection"]["condition"] == CONDITION_NORMAL_REVIEW
    assert below_high_band["final_recommendation"].actions == ["OWNER_REVIEW"]


def test_route_boundary_budget_threshold(policy, make_event):
    workflow_store, audit_store = _isolated()
    above_budget = run_workflow_graph(
        make_event(
            baseline_cost=10_000,
            current_cost=11_000,
            budget_threshold=10_500,
        ),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert above_budget["route_selection"]["condition"] == CONDITION_BUDGET_BREACH
    assert above_budget["route_selection"]["route"] == ROUTE_ESCALATION_PATH
    assert above_budget["final_recommendation"].actions == ["BUDGET_ESCALATION"]

    workflow_store, audit_store = _isolated()
    at_budget = run_workflow_graph(
        make_event(
            baseline_cost=10_000,
            current_cost=11_000,
            budget_threshold=11_000,
        ),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert at_budget["route_selection"]["condition"] == CONDITION_NORMAL_REVIEW
    assert at_budget["route_selection"]["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert at_budget["final_recommendation"].actions == ["NO_ACTION"]


def test_route_boundary_owner_gap_and_tag_gap(policy, make_event):
    workflow_store, audit_store = _isolated()
    owner_missing = run_workflow_graph(
        make_event(owner=None),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert owner_missing["route_selection"]["condition"] == CONDITION_TAG_GAP
    assert owner_missing["route_selection"]["route"] == ROUTE_TAGGING_PATH
    assert "missing owner" in owner_missing["route_selection"]["reason"]
    assert owner_missing["final_recommendation"].actions == ["TAGGING_FIX"]

    workflow_store, audit_store = _isolated()
    tag_missing = run_workflow_graph(
        make_event(
            tags={"environment": "production", "team": "platform-team"},
        ),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert tag_missing["route_selection"]["condition"] == CONDITION_TAG_GAP
    assert tag_missing["route_selection"]["route"] == ROUTE_TAGGING_PATH
    assert "tag:cost_center" in tag_missing["route_selection"]["reason"]
    assert tag_missing["final_recommendation"].actions == ["TAGGING_FIX"]


# --- Traceability and contracts --------------------------------------------


def test_route_selection_is_traced_and_logged(policy, caplog):
    with caplog.at_level(logging.INFO, logger="app.services.workflow_graph"):
        state, _, _ = _run_scenario_isolated("C_BUDGET_BREACH", policy)

    route_entry = next(
        entry for entry in state["graph_trace"] if entry["node"] == "route_escalation"
    )
    assert route_entry["status"] == "COMPLETED"
    assert "Route escalation_path selected for condition BUDGET_BREACH" in (
        route_entry["summary"]
    )
    assert "92,000.00 USD" in route_entry["summary"]
    assert route_entry["entered_at"]
    assert route_entry["completed_at"]
    assert route_entry["duration_ms"] >= 0

    messages = [record.getMessage() for record in caplog.records]
    assert any(
        "route_evaluated" in message
        and "route=escalation_path" in message
        and "condition=BUDGET_BREACH" in message
        for message in messages
    )
    assert any(
        "route_selected" in message
        and "destination=route_escalation" in message
        for message in messages
    )
    assert any("node_enter node=route_escalation" in message for message in messages)
    assert any("node_exit node=route_escalation" in message for message in messages)


def test_route_data_stays_internal_to_graph_state(policy):
    workflow_store, audit_store = _isolated()
    context = run_workflow(
        SCENARIO_C.event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    payload = context.model_dump(mode="json")
    assert "graph_trace" not in payload
    assert "route_selection" not in payload
    assert "route" not in payload
    assert set(payload) == {
        "workflow_id",
        "scenario_id",
        "status",
        "cost_event",
        "validated_event",
        "validation_result",
        "variance_metrics",
        "ownership_status",
        "budget_flags",
        "change_context",
        "agent_outputs",
        "final_recommendation",
        "explanation",
        "audit_reference",
        "errors",
        "submitted_at",
        "completed_at",
    }

    record = audit_store.get(context.audit_reference)
    assert record is not None
    record_payload = record.model_dump(mode="json")
    assert "route_selection" not in record_payload
    assert "graph_trace" not in record_payload


def test_api_response_contract_is_unchanged(client):
    response = client.post("/api/scenarios/B_UNEXPLAINED_SPIKE/run")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert "route_selection" not in body
    assert "graph_trace" not in body
    decision = body["final_recommendation"]
    assert decision["actions"] == ["INVESTIGATE_SPIKE"]
    assert body["explanation"]["headline"] == (
        "1 recommendation for res-data-lake-07: INVESTIGATE_SPIKE."
    )
    assert body["audit_reference"] == f"AUD-{body['workflow_id']}"


def test_workflow_store_isolation_between_runs(policy):
    workflow_store, audit_store = _isolated()
    first = run_workflow(
        SCENARIO_A.event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    second = run_workflow(
        SCENARIO_B.event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert first.workflow_id != second.workflow_id
    assert first.audit_reference != second.audit_reference
    assert workflow_store.get(first.workflow_id).final_recommendation.actions == [
        "OWNER_REVIEW"
    ]
    assert workflow_store.get(second.workflow_id).final_recommendation.actions == [
        "INVESTIGATE_SPIKE"
    ]

    other_workflow_store, other_audit_store = _isolated()
    assert other_workflow_store.get(first.workflow_id) is None
    assert other_audit_store.get(first.audit_reference) is None


@pytest.mark.parametrize(
    ("scenario_id", "action", "route"),
    [
        ("A_EXPECTED_GROWTH", "OWNER_REVIEW", ROUTE_NORMAL_REVIEW_PATH),
        ("B_UNEXPLAINED_SPIKE", "INVESTIGATE_SPIKE", ROUTE_INVESTIGATION_PATH),
        ("C_BUDGET_BREACH", "BUDGET_ESCALATION", ROUTE_ESCALATION_PATH),
        ("D_SIMULTANEOUS_FINDINGS", "TAGGING_FIX", ROUTE_TAGGING_PATH),
    ],
)
def test_each_route_keeps_explanation_evidence_and_audit(
    policy, scenario_id, action, route
):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        SCENARIOS[scenario_id].event,
        policy=policy,
        scenario_id=scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert state["route_selection"]["route"] == route
    decision = state["final_recommendation"]
    assert decision is not None
    assert action in decision.actions
    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.evidence
    assert explanation.rule_reasons == decision.reasons
    assert audit_store.get(state["audit_reference"]) is not None
    assert workflow_store.get(state["workflow_id"]) is not None


def test_run_scenario_facade_preserves_result(policy):
    workflow_store, audit_store = _isolated()
    context = run_scenario(
        "B_UNEXPLAINED_SPIKE",
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    assert context is not None
    assert context.status == "COMPLETED"
    assert context.final_recommendation.actions == ["INVESTIGATE_SPIKE"]
    assert context.explanation is not None
    assert context.explanation.evidence
    assert audit_store.get(context.audit_reference) is not None
