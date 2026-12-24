"""Phase 2.2 tests: deterministic LangGraph conditional routing.

Routing happens after the FinOps Decision Agent. These tests prove that the
graph selects the expected route from the decision action set, runs a route
handler that prepares a distinct structured route_context, converges on the
shared explanation/audit node, records the optional audit route, and keeps the
Phase 1/2.1 business output unchanged.
"""

from __future__ import annotations

import logging

import pytest

import app.services.workflow_graph as workflow_graph
from app.models.agent_outputs import ACTION_ORDER
from app.services.audit_service import build_audit_record, record_audit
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
    CONDITION_MULTI_FINDING,
    CONDITION_NORMAL_REVIEW,
    CONDITION_TAG_GAP,
    CONDITION_WORKFLOW_INCOMPLETE,
    NODE_EXPLANATION_AUDIT,
    NODE_LLM_EXPLANATION,
    NODE_ROUTE_ESCALATION,
    NODE_ROUTE_INPUT_REJECTED,
    NODE_ROUTE_INVESTIGATION,
    NODE_ROUTE_MULTI_FINDING,
    NODE_ROUTE_NORMAL_REVIEW,
    NODE_ROUTE_TAGGING,
    NODE_ROUTE_WORKFLOW_INCOMPLETE,
    ROUTE_ESCALATION_PATH,
    ROUTE_INPUT_REJECTED,
    ROUTE_INVESTIGATION_PATH,
    ROUTE_MULTI_FINDING_PATH,
    ROUTE_NORMAL_REVIEW_PATH,
    ROUTE_TAGGING_PATH,
    ROUTE_WORKFLOW_INCOMPLETE,
    SHARED_NODE_SEQUENCE,
    context_from_state,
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


def _traced_nodes(state) -> list[str]:
    return [entry["node"] for entry in state["graph_trace"]]


def _run_scenario_isolated(scenario_id: str, policy):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        SCENARIOS[scenario_id].event,
        policy=policy,
        scenario_id=scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    return state, workflow_store, audit_store


def _run_event_isolated(event, policy):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )
    return state, workflow_store, audit_store


def _follow_ups(state):
    route_context = state["route_context"]
    assert route_context is not None
    return route_context["follow_ups"]


# --- Test A: normal path ---------------------------------------------------


def test_scenario_a_normal_path_routes_to_normal_review(policy):
    state, workflow_store, audit_store = _run_scenario_isolated(
        "A_EXPECTED_GROWTH", policy
    )

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_NORMAL_REVIEW,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    assert all(entry["status"] == "COMPLETED" for entry in state["graph_trace"])

    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert selection["destination"] == NODE_ROUTE_NORMAL_REVIEW
    assert "approved planned change" in selection["reason"]
    assert "CHG-1042" in selection["reason"]

    route_context = state["route_context"]
    assert route_context == {
        "route": ROUTE_NORMAL_REVIEW_PATH,
        "condition": CONDITION_NORMAL_REVIEW,
        "follow_ups": [
            {
                "action": "OWNER_REVIEW",
                "condition": CONDITION_NORMAL_REVIEW,
                "rules": ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"],
                "facts": {
                    "currency": "USD",
                    "planned_change": True,
                    "change_reference": "CHG-1042",
                    "change_status": "APPROVED_CHANGE_RECORDED",
                    "percentage_variance": 20.0,
                    "direction": "INCREASE",
                    "severity": "MEDIUM",
                },
            }
        ],
    }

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
    assert record.route is not None
    assert record.route.model_dump() == selection
    assert workflow_store.get(state["workflow_id"]) is not None

    # Route nodes are not business agents.
    assert [trace.agent for trace in state["agent_outputs"]] == FIVE_AGENTS
    assert [trace.step for trace in state["agent_outputs"]] == [1, 2, 3, 4, 5]


# --- Test B: alternate investigation path ----------------------------------


def test_scenario_b_alternate_investigation_path(policy):
    state, _, audit_store = _run_scenario_isolated("B_UNEXPLAINED_SPIKE", policy)

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_INVESTIGATION,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    assert all(entry["status"] == "COMPLETED" for entry in state["graph_trace"])

    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_LARGE_UNEXPLAINED
    assert selection["route"] == ROUTE_INVESTIGATION_PATH
    assert selection["destination"] == NODE_ROUTE_INVESTIGATION
    assert "INVESTIGATE_SPIKE" in selection["reason"]
    assert "+80.00%" in selection["reason"]
    assert "no approved planned change" in selection["reason"]

    assert state["route_context"] == {
        "route": ROUTE_INVESTIGATION_PATH,
        "condition": CONDITION_LARGE_UNEXPLAINED,
        "follow_ups": [
            {
                "action": "INVESTIGATE_SPIKE",
                "condition": CONDITION_LARGE_UNEXPLAINED,
                "rules": ["R04_LARGE_UNEXPLAINED_VARIANCE"],
                "facts": {
                    "currency": "USD",
                    "baseline_cost": 60_000.0,
                    "current_cost": 108_000.0,
                    "absolute_variance": 48_000.0,
                    "percentage_variance": 80.0,
                    "direction": "INCREASE",
                    "severity": "HIGH",
                },
            }
        ],
    }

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
    assert record.route is not None
    assert record.route.model_dump() == selection


# --- Test C: escalation path -----------------------------------------------


def test_scenario_c_escalation_path(policy):
    state, _, audit_store = _run_scenario_isolated("C_BUDGET_BREACH", policy)

    assert state["status"] == "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_ESCALATION,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_BUDGET_BREACH
    assert selection["route"] == ROUTE_ESCALATION_PATH
    assert selection["destination"] == NODE_ROUTE_ESCALATION
    assert "92,000.00 USD" in selection["reason"]
    assert "90,000.00 USD" in selection["reason"]

    assert state["route_context"] == {
        "route": ROUTE_ESCALATION_PATH,
        "condition": CONDITION_BUDGET_BREACH,
        "follow_ups": [
            {
                "action": "BUDGET_ESCALATION",
                "condition": CONDITION_BUDGET_BREACH,
                "rules": ["R03_BUDGET_THRESHOLD_BREACH"],
                "facts": {
                    "currency": "USD",
                    "budget_threshold": 90_000.0,
                    "current_cost": 92_000.0,
                    "budget_excess": 2_000.0,
                    "budget_utilisation_percent": 102.22,
                    "budget_breached": True,
                },
            }
        ],
    }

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
    assert record.route is not None
    assert record.route.model_dump() == selection


# --- Scenario D: all three simultaneous recommendations --------------------


def test_scenario_d_uses_multi_finding_path_with_all_three_follow_ups(policy):
    state, _, audit_store = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)

    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_MULTI_FINDING,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    assert all(entry["status"] == "COMPLETED" for entry in state["graph_trace"])

    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_MULTI_FINDING
    assert selection["route"] == ROUTE_MULTI_FINDING_PATH
    assert selection["destination"] == NODE_ROUTE_MULTI_FINDING
    assert selection["reason"] == (
        "Decision actions apply together without a route priority: "
        "TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE. "
        "All 3 follow-ups are prepared."
    )

    follow_ups = _follow_ups(state)
    assert [follow_up["action"] for follow_up in follow_ups] == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert [follow_up["condition"] for follow_up in follow_ups] == [
        CONDITION_TAG_GAP,
        CONDITION_BUDGET_BREACH,
        CONDITION_LARGE_UNEXPLAINED,
    ]
    assert follow_ups[0] == {
        "action": "TAGGING_FIX",
        "condition": CONDITION_TAG_GAP,
        "rules": ["R01_OWNER_MISSING", "R02_REQUIRED_TAGS_MISSING"],
        "facts": {
            "owner": None,
            "owner_found": False,
            "missing_metadata": ["owner", "tag:team", "tag:cost_center"],
            "missing_tags": ["team", "cost_center"],
        },
    }
    assert follow_ups[1] == {
        "action": "BUDGET_ESCALATION",
        "condition": CONDITION_BUDGET_BREACH,
        "rules": ["R03_BUDGET_THRESHOLD_BREACH"],
        "facts": {
            "currency": "USD",
            "budget_threshold": 30_000.0,
            "current_cost": 46_000.0,
            "budget_excess": 16_000.0,
            "budget_utilisation_percent": 153.33,
            "budget_breached": True,
        },
    }
    assert follow_ups[2] == {
        "action": "INVESTIGATE_SPIKE",
        "condition": CONDITION_LARGE_UNEXPLAINED,
        "rules": ["R04_LARGE_UNEXPLAINED_VARIANCE"],
        "facts": {
            "currency": "USD",
            "baseline_cost": 20_000.0,
            "current_cost": 46_000.0,
            "absolute_variance": 26_000.0,
            "percentage_variance": 130.0,
            "direction": "INCREASE",
            "severity": "HIGH",
        },
    }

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
    assert len(decision.evidence) == 9

    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.headline == (
        "3 recommendations for res-legacy-report-02: "
        "TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE."
    )
    assert explanation.rule_reasons == decision.reasons
    assert explanation.evidence

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert record.route is not None
    assert record.route.model_dump() == selection
    assert record.fallback_status == "NONE"


def test_missing_owner_plus_moderate_unexplained_variance_prepares_both_follow_ups(
    policy, make_event
):
    state, _, audit_store = _run_event_isolated(
        make_event(owner=None, current_cost=12_500, budget_threshold=50_000),
        policy,
    )

    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_MULTI_FINDING,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_MULTI_FINDING
    assert selection["route"] == ROUTE_MULTI_FINDING_PATH
    assert selection["destination"] == NODE_ROUTE_MULTI_FINDING
    assert "TAGGING_FIX" in selection["reason"]
    assert "OWNER_REVIEW" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == ["TAGGING_FIX", "OWNER_REVIEW"]
    assert decision.triggered_rules == [
        "R01_OWNER_MISSING",
        "R05_MODERATE_UNEXPLAINED_VARIANCE",
    ]
    assert decision.priority == "MEDIUM"
    assert decision.score == 55

    follow_ups = _follow_ups(state)
    assert [follow_up["action"] for follow_up in follow_ups] == [
        "TAGGING_FIX",
        "OWNER_REVIEW",
    ]
    assert follow_ups[0] == {
        "action": "TAGGING_FIX",
        "condition": CONDITION_TAG_GAP,
        "rules": ["R01_OWNER_MISSING"],
        "facts": {
            "owner": None,
            "owner_found": False,
            "missing_metadata": ["owner"],
            "missing_tags": [],
        },
    }
    assert follow_ups[1] == {
        "action": "OWNER_REVIEW",
        "condition": CONDITION_NORMAL_REVIEW,
        "rules": ["R05_MODERATE_UNEXPLAINED_VARIANCE"],
        "facts": {
            "currency": "USD",
            "planned_change": False,
            "change_reference": None,
            "change_status": "NO_CHANGE_RECORDED",
            "percentage_variance": 25.0,
            "direction": "INCREASE",
            "severity": "MEDIUM",
        },
    }

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == ["TAGGING_FIX", "OWNER_REVIEW"]
    assert record.route is not None
    assert record.route.route == ROUTE_MULTI_FINDING_PATH


# --- All single-action routes and all rule-valid multi-action combinations -


@pytest.mark.parametrize(
    (
        "event_overrides",
        "expected_action",
        "expected_route",
        "expected_node",
        "expected_condition",
        "expected_rules",
        "expected_facts",
    ),
    [
        (
            {"owner": None},
            "TAGGING_FIX",
            ROUTE_TAGGING_PATH,
            NODE_ROUTE_TAGGING,
            CONDITION_TAG_GAP,
            ["R01_OWNER_MISSING"],
            {
                "owner": None,
                "owner_found": False,
                "missing_metadata": ["owner"],
                "missing_tags": [],
            },
        ),
        (
            {"current_cost": 11_000, "budget_threshold": 10_500},
            "BUDGET_ESCALATION",
            ROUTE_ESCALATION_PATH,
            NODE_ROUTE_ESCALATION,
            CONDITION_BUDGET_BREACH,
            ["R03_BUDGET_THRESHOLD_BREACH"],
            {
                "currency": "USD",
                "budget_threshold": 10_500.0,
                "current_cost": 11_000.0,
                "budget_excess": 500.0,
                "budget_utilisation_percent": 104.76,
                "budget_breached": True,
            },
        ),
        (
            {"current_cost": 16_000, "budget_threshold": 50_000},
            "INVESTIGATE_SPIKE",
            ROUTE_INVESTIGATION_PATH,
            NODE_ROUTE_INVESTIGATION,
            CONDITION_LARGE_UNEXPLAINED,
            ["R04_LARGE_UNEXPLAINED_VARIANCE"],
            {
                "currency": "USD",
                "baseline_cost": 10_000.0,
                "current_cost": 16_000.0,
                "absolute_variance": 6_000.0,
                "percentage_variance": 60.0,
                "direction": "INCREASE",
                "severity": "HIGH",
            },
        ),
        (
            {"current_cost": 12_500, "budget_threshold": 50_000},
            "OWNER_REVIEW",
            ROUTE_NORMAL_REVIEW_PATH,
            NODE_ROUTE_NORMAL_REVIEW,
            CONDITION_NORMAL_REVIEW,
            ["R05_MODERATE_UNEXPLAINED_VARIANCE"],
            {
                "currency": "USD",
                "planned_change": False,
                "change_reference": None,
                "change_status": "NO_CHANGE_RECORDED",
                "percentage_variance": 25.0,
                "direction": "INCREASE",
                "severity": "MEDIUM",
            },
        ),
        (
            {},
            "NO_ACTION",
            ROUTE_NORMAL_REVIEW_PATH,
            NODE_ROUTE_NORMAL_REVIEW,
            CONDITION_NORMAL_REVIEW,
            ["R07_NO_FINDINGS"],
            {"decision_status": "RECOMMENDED"},
        ),
    ],
)
def test_every_single_action_uses_its_single_route_with_distinct_facts(
    policy,
    make_event,
    event_overrides,
    expected_action,
    expected_route,
    expected_node,
    expected_condition,
    expected_rules,
    expected_facts,
):
    state, _, audit_store = _run_event_isolated(make_event(**event_overrides), policy)

    assert _traced_nodes(state) == [
        *SHARED,
        expected_node,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["route"] == expected_route
    assert selection["condition"] == expected_condition
    assert selection["destination"] == expected_node

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == [expected_action]
    assert decision.triggered_rules == expected_rules

    assert state["route_context"] == {
        "route": expected_route,
        "condition": expected_condition,
        "follow_ups": [
            {
                "action": expected_action,
                "condition": expected_condition,
                "rules": expected_rules,
                "facts": expected_facts,
            }
        ],
    }
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.route is not None
    assert record.route.model_dump() == selection


@pytest.mark.parametrize(
    ("event_overrides", "expected_actions", "expected_rules", "expected_conditions"),
    [
        (
            {"owner": None, "current_cost": 11_000, "budget_threshold": 10_500},
            ["TAGGING_FIX", "BUDGET_ESCALATION"],
            ["R01_OWNER_MISSING", "R03_BUDGET_THRESHOLD_BREACH"],
            [CONDITION_TAG_GAP, CONDITION_BUDGET_BREACH],
        ),
        (
            {"owner": None, "current_cost": 16_000, "budget_threshold": 50_000},
            ["TAGGING_FIX", "INVESTIGATE_SPIKE"],
            ["R01_OWNER_MISSING", "R04_LARGE_UNEXPLAINED_VARIANCE"],
            [CONDITION_TAG_GAP, CONDITION_LARGE_UNEXPLAINED],
        ),
        (
            {"current_cost": 16_000, "budget_threshold": 15_000},
            ["BUDGET_ESCALATION", "INVESTIGATE_SPIKE"],
            ["R03_BUDGET_THRESHOLD_BREACH", "R04_LARGE_UNEXPLAINED_VARIANCE"],
            [CONDITION_BUDGET_BREACH, CONDITION_LARGE_UNEXPLAINED],
        ),
        (
            {"current_cost": 12_500, "budget_threshold": 11_000},
            ["BUDGET_ESCALATION", "OWNER_REVIEW"],
            ["R03_BUDGET_THRESHOLD_BREACH", "R05_MODERATE_UNEXPLAINED_VARIANCE"],
            [CONDITION_BUDGET_BREACH, CONDITION_NORMAL_REVIEW],
        ),
        (
            {"owner": None, "current_cost": 12_500, "budget_threshold": 11_000},
            ["TAGGING_FIX", "BUDGET_ESCALATION", "OWNER_REVIEW"],
            [
                "R01_OWNER_MISSING",
                "R03_BUDGET_THRESHOLD_BREACH",
                "R05_MODERATE_UNEXPLAINED_VARIANCE",
            ],
            [CONDITION_TAG_GAP, CONDITION_BUDGET_BREACH, CONDITION_NORMAL_REVIEW],
        ),
    ],
)
def test_multi_action_combinations_prepare_all_follow_ups(
    policy,
    make_event,
    event_overrides,
    expected_actions,
    expected_rules,
    expected_conditions,
):
    state, _, audit_store = _run_event_isolated(make_event(**event_overrides), policy)

    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_MULTI_FINDING,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["route"] == ROUTE_MULTI_FINDING_PATH
    assert selection["condition"] == CONDITION_MULTI_FINDING
    assert selection["destination"] == NODE_ROUTE_MULTI_FINDING
    assert "without a route priority" in selection["reason"]

    decision = state["final_recommendation"]
    assert decision is not None
    assert decision.actions == expected_actions
    assert decision.triggered_rules == expected_rules

    follow_ups = _follow_ups(state)
    assert [follow_up["action"] for follow_up in follow_ups] == expected_actions
    assert [follow_up["condition"] for follow_up in follow_ups] == expected_conditions
    assert [
        rule for follow_up in follow_ups for rule in follow_up["rules"]
    ] == expected_rules
    assert all(follow_up["facts"] for follow_up in follow_ups)

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == expected_actions
    assert record.route is not None
    assert record.route.route == ROUTE_MULTI_FINDING_PATH


# --- Invalid input, incomplete workflow, agent and decision failures -------


def test_invalid_input_routes_to_input_rejected(policy, make_event):
    state, workflow_store, audit_store = _run_event_isolated(
        make_event(baseline_cost=0), policy
    )

    assert state["status"] == "INVALID_INPUT"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_INPUT_REJECTED,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_INPUT_REJECTED
    assert selection["route"] == ROUTE_INPUT_REJECTED
    assert selection["destination"] == NODE_ROUTE_INPUT_REJECTED
    assert "INVALID_INPUT" in selection["reason"]

    follow_ups = _follow_ups(state)
    assert len(follow_ups) == 1
    assert follow_ups[0]["action"] is None
    assert follow_ups[0]["condition"] == CONDITION_INPUT_REJECTED
    assert follow_ups[0]["rules"] == ["R00_INPUT_VALIDATION_FAILED"]
    facts = follow_ups[0]["facts"]
    assert facts["decision_status"] == "INVALID_INPUT"
    assert facts["error_count"] == len(facts["validation_errors"])
    assert facts["error_count"] > 0
    assert any("baseline_cost" in error for error in facts["validation_errors"])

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
    assert record.route is not None
    assert record.route.model_dump() == selection
    assert workflow_store.get(state["workflow_id"]) is not None


def test_domain_agent_failure_routes_to_workflow_incomplete(
    policy, make_event, monkeypatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated variance failure")

    monkeypatch.setattr(workflow_graph, "run_variance_analysis", boom)
    state, workflow_store, audit_store = _run_event_isolated(make_event(), policy)

    assert state["status"] == "FAILED"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_WORKFLOW_INCOMPLETE,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["route"] == ROUTE_WORKFLOW_INCOMPLETE
    assert selection["destination"] == NODE_ROUTE_WORKFLOW_INCOMPLETE
    assert "missing output(s): variance_metrics" in selection["reason"]

    follow_ups = _follow_ups(state)
    assert len(follow_ups) == 1
    assert follow_ups[0]["action"] is None
    assert follow_ups[0]["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert follow_ups[0]["rules"] == ["R90_WORKFLOW_INCOMPLETE"]
    facts = follow_ups[0]["facts"]
    assert facts["decision_available"] is True
    assert facts["decision_status"] == "INCOMPLETE"
    assert facts["missing_outputs"] == ["variance_metrics"]
    assert any("Variance Agent failed" in error for error in facts["agent_errors"])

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
    assert record.route is not None
    assert record.route.model_dump() == selection
    assert workflow_store.get(state["workflow_id"]) is not None


def test_decision_agent_failure_still_routes_and_finalizes(
    policy, make_event, monkeypatch
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated decision failure")

    monkeypatch.setattr(workflow_graph, "run_finops_decision", boom)
    state, workflow_store, audit_store = _run_event_isolated(make_event(), policy)

    assert state["status"] == "FAILED"
    assert state["status"] != "COMPLETED"
    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_WORKFLOW_INCOMPLETE,
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    trace_statuses = {entry["node"]: entry["status"] for entry in state["graph_trace"]}
    assert trace_statuses["finops_decision"] == "FAILED"
    assert trace_statuses[NODE_ROUTE_WORKFLOW_INCOMPLETE] == "COMPLETED"
    assert trace_statuses[NODE_LLM_EXPLANATION] == "COMPLETED"
    assert trace_statuses[NODE_EXPLANATION_AUDIT] == "COMPLETED"
    selection = state["route_selection"]
    assert selection is not None
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["route"] == ROUTE_WORKFLOW_INCOMPLETE
    assert "produced no output" in selection["reason"]

    follow_ups = _follow_ups(state)
    assert len(follow_ups) == 1
    assert follow_ups[0]["action"] is None
    assert follow_ups[0]["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert follow_ups[0]["rules"] == []
    facts = follow_ups[0]["facts"]
    assert facts["decision_available"] is False
    assert facts["decision_status"] is None
    assert facts["missing_outputs"] == []
    assert any("FinOps Decision Agent failed" in error for error in facts["agent_errors"])

    assert state["final_recommendation"] is None
    assert state["explanation"] is not None
    assert state["explanation"].headline == (
        "No recommendation is available for this workflow."
    )
    assert any("FinOps Decision Agent failed" in error for error in state["errors"])
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == []
    assert record.status == "FAILED"
    assert record.fallback_status == "AGENT_FAILURE"
    assert any("FinOps Decision Agent failed" in error for error in record.errors)
    assert record.errors == state["errors"]
    assert record.route is not None
    assert record.route.route == ROUTE_WORKFLOW_INCOMPLETE
    assert record.route.model_dump() == selection
    assert workflow_store.get(state["workflow_id"]) is not None


# --- Scenario E/F normal review and routing boundaries ---------------------


@pytest.mark.parametrize(
    ("scenario_id", "expected_rule", "expected_action", "expected_facts"),
    [
        (
            "E_NO_ACTION",
            "R07_NO_FINDINGS",
            "NO_ACTION",
            {"decision_status": "RECOMMENDED"},
        ),
        (
            "F_MODERATE_UNEXPLAINED",
            "R05_MODERATE_UNEXPLAINED_VARIANCE",
            "OWNER_REVIEW",
            {
                "currency": "USD",
                "planned_change": False,
                "change_reference": None,
                "change_status": "NO_CHANGE_RECORDED",
                "percentage_variance": 37.5,
                "direction": "INCREASE",
                "severity": "MEDIUM",
            },
        ),
    ],
)
def test_no_action_and_moderate_growth_use_normal_review_path(
    policy, scenario_id, expected_rule, expected_action, expected_facts
):
    state, _, audit_store = _run_scenario_isolated(scenario_id, policy)

    assert _traced_nodes(state) == [
        *SHARED,
        NODE_ROUTE_NORMAL_REVIEW,
        NODE_LLM_EXPLANATION,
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
    assert state["route_context"] == {
        "route": ROUTE_NORMAL_REVIEW_PATH,
        "condition": CONDITION_NORMAL_REVIEW,
        "follow_ups": [
            {
                "action": expected_action,
                "condition": CONDITION_NORMAL_REVIEW,
                "rules": [expected_rule],
                "facts": expected_facts,
            }
        ],
    }
    assert state["explanation"] is not None
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.route is not None
    assert record.route.model_dump() == selection


def test_evaluate_route_has_no_invented_precedence_and_uses_action_sets(policy):
    assert not hasattr(workflow_graph, "ROUTE_ACTION_PRECEDENCE")

    state, _, _ = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)
    decision = state["final_recommendation"]
    assert decision is not None

    # Reversing the action order must not pick a different route or reorder
    # the decision actions.
    reversed_actions = list(reversed(decision.actions))
    state["final_recommendation"] = decision.model_copy(
        update={"actions": reversed_actions}
    )
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_MULTI_FINDING
    assert selection["route"] == ROUTE_MULTI_FINDING_PATH
    assert selection["destination"] == NODE_ROUTE_MULTI_FINDING
    assert all(action in selection["reason"] for action in reversed_actions)
    assert route_after_decision(state) == NODE_ROUTE_MULTI_FINDING
    assert state["final_recommendation"].actions == reversed_actions

    # Every combination of two or more valid review actions uses the same
    # multi-finding path, independent of order.
    review_actions = [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
        "OWNER_REVIEW",
    ]
    combinations = [
        list(pair)
        for index, first in enumerate(review_actions)
        for pair in ([first, other] for other in review_actions[index + 1 :])
    ]
    combinations.extend(
        [
            ["TAGGING_FIX", "BUDGET_ESCALATION", "INVESTIGATE_SPIKE"],
            ["TAGGING_FIX", "BUDGET_ESCALATION", "OWNER_REVIEW"],
            ["TAGGING_FIX", "INVESTIGATE_SPIKE", "OWNER_REVIEW"],
            ["BUDGET_ESCALATION", "INVESTIGATE_SPIKE", "OWNER_REVIEW"],
            review_actions,
        ]
    )
    for actions in combinations:
        state["final_recommendation"] = decision.model_copy(
            update={"actions": actions}
        )
        selection = evaluate_route(state)
        assert selection["route"] == ROUTE_MULTI_FINDING_PATH
        assert selection["condition"] == CONDITION_MULTI_FINDING
        assert selection["destination"] == NODE_ROUTE_MULTI_FINDING
        assert route_after_decision(state) == NODE_ROUTE_MULTI_FINDING
        assert state["final_recommendation"].actions == actions

    # Normal review path: OWNER_REVIEW without an approved change, then no
    # action, then missing decision output.
    state["final_recommendation"] = decision.model_copy(
        update={"actions": ["OWNER_REVIEW"]}
    )
    assert evaluate_route(state)["condition"] == CONDITION_NORMAL_REVIEW
    assert "moderate variance" in evaluate_route(state)["reason"]
    assert route_after_decision(state) == NODE_ROUTE_NORMAL_REVIEW

    state["final_recommendation"] = decision.model_copy(
        update={"actions": ["NO_ACTION"]}
    )
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert "NO_ACTION" in selection["reason"]

    state["final_recommendation"] = None
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_WORKFLOW_INCOMPLETE
    assert selection["destination"] == NODE_ROUTE_WORKFLOW_INCOMPLETE


def test_action_order_is_not_changed_by_routing(policy):
    state, _, _ = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)
    decision = state["final_recommendation"]
    assert decision is not None
    triggered_actions = {
        evaluation.action for evaluation in decision.rule_evaluations if evaluation.triggered
    }
    assert decision.actions == [
        action for action in ACTION_ORDER if action in triggered_actions
    ]


def test_planned_change_owner_review_reason_is_grounded(policy):
    state, _, _ = _run_scenario_isolated("A_EXPECTED_GROWTH", policy)
    selection = evaluate_route(state)
    assert selection["condition"] == CONDITION_NORMAL_REVIEW
    assert selection["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert "OWNER_REVIEW" in selection["reason"]
    assert "CHG-1042" in selection["reason"]


def test_route_boundary_large_variance_band(policy, make_event):
    at_high_band, _, _ = _run_event_isolated(
        make_event(
            baseline_cost=10_000,
            current_cost=15_000,
            budget_threshold=20_000,
        ),
        policy,
    )
    assert at_high_band["route_selection"]["route"] == ROUTE_INVESTIGATION_PATH
    assert at_high_band["final_recommendation"].actions == ["INVESTIGATE_SPIKE"]

    below_high_band, _, _ = _run_event_isolated(
        make_event(
            baseline_cost=10_000,
            current_cost=14_900,
            budget_threshold=20_000,
        ),
        policy,
    )
    assert below_high_band["route_selection"]["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert below_high_band["route_selection"]["condition"] == CONDITION_NORMAL_REVIEW
    assert below_high_band["final_recommendation"].actions == ["OWNER_REVIEW"]


def test_route_boundary_budget_threshold(policy, make_event):
    above_budget, _, _ = _run_event_isolated(
        make_event(
            baseline_cost=10_000,
            current_cost=11_000,
            budget_threshold=10_500,
        ),
        policy,
    )
    assert above_budget["route_selection"]["condition"] == CONDITION_BUDGET_BREACH
    assert above_budget["route_selection"]["route"] == ROUTE_ESCALATION_PATH
    assert above_budget["final_recommendation"].actions == ["BUDGET_ESCALATION"]

    at_budget, _, _ = _run_event_isolated(
        make_event(
            baseline_cost=10_000,
            current_cost=11_000,
            budget_threshold=11_000,
        ),
        policy,
    )
    assert at_budget["route_selection"]["condition"] == CONDITION_NORMAL_REVIEW
    assert at_budget["route_selection"]["route"] == ROUTE_NORMAL_REVIEW_PATH
    assert at_budget["final_recommendation"].actions == ["NO_ACTION"]


def test_route_boundary_owner_gap_and_tag_gap(policy, make_event):
    owner_missing, _, _ = _run_event_isolated(make_event(owner=None), policy)
    assert owner_missing["route_selection"]["condition"] == CONDITION_TAG_GAP
    assert owner_missing["route_selection"]["route"] == ROUTE_TAGGING_PATH
    assert "missing owner" in owner_missing["route_selection"]["reason"]
    assert owner_missing["final_recommendation"].actions == ["TAGGING_FIX"]
    assert _follow_ups(owner_missing)[0]["facts"]["missing_metadata"] == ["owner"]

    tag_missing, _, _ = _run_event_isolated(
        make_event(
            tags={"environment": "production", "team": "platform-team"},
        ),
        policy,
    )
    assert tag_missing["route_selection"]["condition"] == CONDITION_TAG_GAP
    assert tag_missing["route_selection"]["route"] == ROUTE_TAGGING_PATH
    assert "tag:cost_center" in tag_missing["route_selection"]["reason"]
    assert tag_missing["final_recommendation"].actions == ["TAGGING_FIX"]
    assert _follow_ups(tag_missing)[0]["facts"]["missing_metadata"] == [
        "tag:cost_center"
    ]


# --- Traceability and contracts --------------------------------------------


def test_route_selection_and_context_are_traced_and_logged(policy, caplog):
    with caplog.at_level(logging.INFO, logger="app.services.workflow_graph"):
        state, _, _ = _run_scenario_isolated("C_BUDGET_BREACH", policy)

    route_entry = next(
        entry
        for entry in state["graph_trace"]
        if entry["node"] == NODE_ROUTE_ESCALATION
    )
    assert route_entry["status"] == "COMPLETED"
    assert "Route escalation_path selected for condition BUDGET_BREACH" in (
        route_entry["summary"]
    )
    assert "92,000.00 USD" in route_entry["summary"]
    assert "Prepared 1 follow-up(s): BUDGET_ESCALATION." in route_entry["summary"]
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
    assert any(
        "route_context_prepared" in message
        and "route=escalation_path" in message
        and "follow_ups=BUDGET_ESCALATION" in message
        for message in messages
    )
    assert any("node_enter node=route_escalation" in message for message in messages)
    assert any("node_exit node=route_escalation" in message for message in messages)


def test_multi_finding_trace_lists_all_follow_ups(policy):
    state, _, _ = _run_scenario_isolated("D_SIMULTANEOUS_FINDINGS", policy)
    route_entry = next(
        entry
        for entry in state["graph_trace"]
        if entry["node"] == NODE_ROUTE_MULTI_FINDING
    )
    assert "Route multi_finding_path selected for condition MULTI_FINDING" in (
        route_entry["summary"]
    )
    assert "Prepared 3 follow-up(s): TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE." in (
        route_entry["summary"]
    )


def test_route_data_stays_internal_to_graph_state(policy):
    state, _, audit_store = _run_scenario_isolated("C_BUDGET_BREACH", policy)
    context = context_from_state(state)
    payload = context.model_dump(mode="json")
    assert "graph_trace" not in payload
    assert "route_selection" not in payload
    assert "route_context" not in payload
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
    assert "route_context" not in record_payload
    assert "graph_trace" not in record_payload
    assert record_payload["route"] == state["route_selection"]


def test_every_route_records_optional_audit_route(policy):
    for scenario_id in SCENARIOS:
        state, _, audit_store = _run_scenario_isolated(scenario_id, policy)
        selection = state["route_selection"]
        record = audit_store.get(state["audit_reference"])
        assert selection is not None
        assert record is not None
        assert record.route is not None
        assert record.route.model_dump() == selection


def test_audit_route_extension_is_backward_compatible(policy):
    state, _, _ = _run_scenario_isolated("C_BUDGET_BREACH", policy)
    context = context_from_state(state)
    selection = state["route_selection"]
    assert selection is not None

    legacy = build_audit_record(context, policy)
    assert legacy.route is None
    legacy_payload = legacy.model_dump(mode="json")
    assert set(legacy_payload) == {
        "audit_id",
        "workflow_id",
        "scenario_id",
        "executed_at",
        "input_reference",
        "input_hash",
        "policy",
        "agent_sequence",
        "agent_outputs",
        "triggered_rules",
        "final_actions",
        "explanation_summary",
        "errors",
        "fallback_status",
        "status",
        "route",
        "llm",
    }

    with_route = build_audit_record(context, policy, route_selection=selection)
    assert with_route.route is not None
    assert with_route.route.model_dump() == selection
    without_route_content = with_route.model_dump(exclude={"route", "executed_at"})
    legacy_content = legacy.model_dump(exclude={"route", "executed_at"})
    assert without_route_content == legacy_content

    legacy_store = AuditStore()
    legacy_stored = record_audit(context, policy, legacy_store)
    assert legacy_stored.route is None
    assert legacy_store.get(legacy_stored.audit_id) is not None

    route_store = AuditStore()
    routed_stored = record_audit(
        context, policy, route_store, route_selection=selection
    )
    assert routed_stored.route is not None
    assert routed_stored.route.model_dump() == selection
    assert route_store.get(routed_stored.audit_id) is not None


def test_api_response_contract_is_unchanged(client):
    response = client.post("/api/scenarios/B_UNEXPLAINED_SPIKE/run")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert "route_selection" not in body
    assert "route_context" not in body
    assert "route" not in body
    assert "graph_trace" not in body
    decision = body["final_recommendation"]
    assert decision["actions"] == ["INVESTIGATE_SPIKE"]
    assert body["explanation"]["headline"] == (
        "1 recommendation for res-data-lake-07: INVESTIGATE_SPIKE."
    )
    # Phase 2.3 adds the optional LLM field only; deterministic text is unchanged.
    assert body["explanation"]["llm"]["status"] == "DISABLED"
    assert body["explanation"]["llm"]["llm_used"] is False
    assert body["audit_reference"] == f"AUD-{body['workflow_id']}"

    audit_record = client.get(f"/api/audit/{body['audit_reference']}")
    assert audit_record.status_code == 200
    audit_body = audit_record.json()
    assert audit_body["status"] == "COMPLETED"
    assert audit_body["final_actions"] == ["INVESTIGATE_SPIKE"]
    assert audit_body["llm"]["status"] == "DISABLED"
    assert audit_body["llm"]["llm_used"] is False
    assert audit_body["route"] == {
        "condition": CONDITION_LARGE_UNEXPLAINED,
        "route": ROUTE_INVESTIGATION_PATH,
        "destination": NODE_ROUTE_INVESTIGATION,
        "reason": audit_body["route"]["reason"],
    }
    assert "INVESTIGATE_SPIKE" in audit_body["route"]["reason"]
    assert "route_selection" not in audit_body
    assert "route_context" not in audit_body
    assert "graph_trace" not in audit_body

    audit_list = client.get("/api/audit")
    assert audit_list.status_code == 200
    assert audit_list.json()[0]["route"]["route"] == ROUTE_INVESTIGATION_PATH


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
        ("D_SIMULTANEOUS_FINDINGS", "TAGGING_FIX", ROUTE_MULTI_FINDING_PATH),
    ],
)
def test_each_route_keeps_explanation_evidence_and_audit(
    policy, scenario_id, action, route
):
    state, workflow_store, audit_store = _run_scenario_isolated(scenario_id, policy)

    assert state["route_selection"]["route"] == route
    assert state["route_context"] is not None
    decision = state["final_recommendation"]
    assert decision is not None
    assert action in decision.actions
    explanation = state["explanation"]
    assert explanation is not None
    assert explanation.evidence
    assert explanation.rule_reasons == decision.reasons
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.route is not None
    assert record.route.model_dump() == state["route_selection"]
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
    record = audit_store.get(context.audit_reference)
    assert record is not None
    assert record.route is not None
    assert record.route.route == ROUTE_INVESTIGATION_PATH
