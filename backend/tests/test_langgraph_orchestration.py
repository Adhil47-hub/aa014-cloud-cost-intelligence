"""LangGraph orchestration tests: Phase 2.1 linear graph, Phase 2.2 routes.

The Phase 2.1 business checks stay in this file. The graph topology checks now
expect the seven deterministic conditional routes added in Phase 2.2,
including the action-set multi-finding route.
"""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

from langgraph.graph.state import CompiledStateGraph

import app.services.workflow_graph as workflow_graph
from app.services.sample_data import SCENARIO_A, SCENARIO_D
from app.services.stores import AuditStore, WorkflowStore
from app.services.workflow_graph import (
    NODE_EXPLANATION_AUDIT,
    ROUTE_DESTINATIONS,
    SHARED_NODE_SEQUENCE,
    WORKFLOW_GRAPH,
    build_workflow_graph,
    run_workflow_graph,
)
from app.services.workflow_orchestrator import run_scenario, run_workflow

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = BACKEND_ROOT / "requirements.txt"
GRAPH_SOURCE = BACKEND_ROOT / "app" / "services" / "workflow_graph.py"

FIVE_AGENTS = [
    "Cost Intake Agent",
    "Variance Agent",
    "Ownership & Tagging Agent",
    "Budget & Change Agent",
    "FinOps Decision Agent",
]

ROUTE_NODES = [
    "route_input_rejected",
    "route_workflow_incomplete",
    "route_tagging",
    "route_escalation",
    "route_investigation",
    "route_multi_finding",
    "route_normal_review",
]

EXPECTED_SHARED_NODES = [
    "context",
    "cost_intake",
    "variance",
    "ownership_tagging",
    "budget_change",
    "finops_decision",
]

EXPECTED_NODES = [
    *EXPECTED_SHARED_NODES,
    *ROUTE_NODES,
    "llm_explanation",
    "explanation_audit",
]

EXPECTED_FIXED_EDGES = [
    ("__start__", "context"),
    ("context", "cost_intake"),
    ("cost_intake", "variance"),
    ("variance", "ownership_tagging"),
    ("ownership_tagging", "budget_change"),
    ("budget_change", "finops_decision"),
    ("llm_explanation", "explanation_audit"),
    ("explanation_audit", "__end__"),
    *[(node, "llm_explanation") for node in ROUTE_NODES],
]

EXPECTED_CONDITIONAL_EDGES = [("finops_decision", node) for node in ROUTE_NODES]


def _isolated():
    return WorkflowStore(), AuditStore()


def _statuses(state) -> dict[str, str]:
    return {entry["node"]: entry["status"] for entry in state["graph_trace"]}


def test_langgraph_is_explicit_backend_dependency():
    lines = [
        line.strip()
        for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line.startswith("langgraph") for line in lines)
    assert importlib.metadata.version("langgraph")


def test_graph_compiles_with_explicit_conditional_routes():
    compiled = build_workflow_graph()

    assert isinstance(compiled, CompiledStateGraph)
    assert isinstance(WORKFLOW_GRAPH, CompiledStateGraph)
    assert list(SHARED_NODE_SEQUENCE) == EXPECTED_SHARED_NODES
    assert sorted(ROUTE_DESTINATIONS.values()) == sorted(ROUTE_NODES)

    drawn = WORKFLOW_GRAPH.get_graph()
    node_ids = {node for node in drawn.nodes if not node.startswith("__")}
    assert node_ids == set(EXPECTED_NODES)

    edges = [(edge.source, edge.target, edge.conditional) for edge in drawn.edges]
    fixed = sorted((source, target) for source, target, cond in edges if not cond)
    conditional = sorted((source, target) for source, target, cond in edges if cond)
    assert fixed == sorted(EXPECTED_FIXED_EDGES)
    assert conditional == sorted(EXPECTED_CONDITIONAL_EDGES)


def test_public_workflow_invocation_uses_compiled_graph(
    policy, monkeypatch, make_event
):
    captured: dict = {}
    real_invoke = WORKFLOW_GRAPH.invoke

    def spy(state, config=None, **kwargs):
        result = real_invoke(state, config=config, **kwargs)
        captured["state"] = result
        return result

    monkeypatch.setattr(WORKFLOW_GRAPH, "invoke", spy)
    workflow_store, audit_store = _isolated()

    context = run_workflow(
        make_event(),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert context.status == "COMPLETED"
    assert "state" in captured
    expected_trace = [
        *EXPECTED_SHARED_NODES,
        "route_normal_review",
        "llm_explanation",
        "explanation_audit",
    ]
    assert [entry["node"] for entry in captured["state"]["graph_trace"]] == expected_trace


def test_valid_workflow_executes_shared_nodes_and_selected_route(policy):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        SCENARIO_D.event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    trace = state["graph_trace"]
    assert [entry["node"] for entry in trace] == [
        *EXPECTED_SHARED_NODES,
        "route_multi_finding",
        "llm_explanation",
        "explanation_audit",
    ]
    assert all(entry["status"] == "COMPLETED" for entry in trace)
    assert all(entry["entered_at"] for entry in trace)
    assert all(entry["completed_at"] for entry in trace)
    assert all(entry["duration_ms"] >= 0 for entry in trace)
    assert all(entry["summary"] for entry in trace)


def test_graph_state_preserves_run_scoped_context(policy):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        SCENARIO_D.event,
        policy=policy,
        scenario_id="D_SIMULTANEOUS_FINDINGS",
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert state["workflow_id"].startswith("WF-")
    assert state["scenario_id"] == "D_SIMULTANEOUS_FINDINGS"
    assert state["cost_event"] == SCENARIO_D.event
    assert state["validated_event"] is not None
    assert state["validation_result"] is not None
    assert state["validation_result"].is_valid is True
    assert state["variance_metrics"] is not None
    assert state["ownership_status"] is not None
    assert state["budget_flags"] is not None
    assert state["change_context"]
    assert [trace.agent for trace in state["agent_outputs"]] == FIVE_AGENTS
    assert [trace.step for trace in state["agent_outputs"]] == [1, 2, 3, 4, 5]
    assert state["final_recommendation"] is not None
    assert state["explanation"] is not None
    assert state["audit_reference"] == f"AUD-{state['workflow_id']}"
    assert state["errors"] == []
    assert state["status"] == "COMPLETED"
    assert state["submitted_at"] is not None
    assert state["completed_at"] is not None
    assert state["route_selection"] is not None
    assert state["route_selection"]["route"] == "multi_finding_path"
    assert state["route_context"] is not None
    assert [
        follow_up["action"] for follow_up in state["route_context"]["follow_ups"]
    ] == ["TAGGING_FIX", "BUDGET_ESCALATION", "INVESTIGATE_SPIKE"]


def test_scenario_d_matches_phase_1_deterministic_output(policy):
    workflow_store, audit_store = _isolated()
    context = run_scenario(
        "D_SIMULTANEOUS_FINDINGS",
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert context is not None
    decision = context.final_recommendation
    assert decision is not None
    assert decision.decision_status == "RECOMMENDED"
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
    assert decision.reasons == [
        "R01_OWNER_MISSING: No owner is recorded for res-legacy-report-02, so no "
        "accountable team can review this cost finding.",
        "R02_REQUIRED_TAGS_MISSING: Required cost-allocation tags are missing: "
        "team, cost_center.",
        "R03_BUDGET_THRESHOLD_BREACH: Current spend 46,000.00 USD exceeds the "
        "budget of 30,000.00 USD by 16,000.00 USD (153.33% of budget).",
        "R04_LARGE_UNEXPLAINED_VARIANCE: Cost increased +130.00% (26,000.00 USD) "
        "above baseline and no approved planned change is recorded. The "
        "large-variance band starts at 50.00%.",
    ]
    assert [(item.source_agent, item.metric, item.value) for item in decision.evidence] == [
        ("Variance Agent", "Baseline cost", "20,000.00 USD"),
        ("Variance Agent", "Current cost", "46,000.00 USD"),
        ("Variance Agent", "Absolute variance", "26,000.00 USD"),
        ("Variance Agent", "Percentage variance", "+130.00%"),
        ("Ownership & Tagging Agent", "Owner", "missing"),
        ("Ownership & Tagging Agent", "Required tags", "missing team, cost_center"),
        ("Budget & Change Agent", "Budget threshold", "30,000.00 USD"),
        ("Budget & Change Agent", "Budget utilisation", "153.33%"),
        ("Budget & Change Agent", "Planned change", "none"),
    ]
    assert [trace.agent for trace in context.agent_outputs] == FIVE_AGENTS
    assert [trace.status for trace in context.agent_outputs] == ["COMPLETED"] * 5
    assert context.explanation is not None
    assert context.explanation.headline == (
        "3 recommendations for res-legacy-report-02: "
        "TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE."
    )


def test_invalid_input_preserves_skip_and_finalize_behavior(policy, make_event):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        make_event(baseline_cost=0),
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    assert state["status"] == "INVALID_INPUT"
    assert _statuses(state) == {
        "context": "COMPLETED",
        "cost_intake": "COMPLETED",
        "variance": "SKIPPED",
        "ownership_tagging": "SKIPPED",
        "budget_change": "SKIPPED",
        "finops_decision": "COMPLETED",
        "route_input_rejected": "COMPLETED",
        "llm_explanation": "COMPLETED",
        "explanation_audit": "COMPLETED",
    }
    assert [entry["node"] for entry in state["graph_trace"]] == [
        *EXPECTED_SHARED_NODES,
        "route_input_rejected",
        "llm_explanation",
        "explanation_audit",
    ]
    assert state["variance_metrics"] is None
    assert state["ownership_status"] is None
    assert state["budget_flags"] is None
    assert [trace.agent for trace in state["agent_outputs"]] == [
        "Cost Intake Agent",
        "FinOps Decision Agent",
    ]
    assert state["final_recommendation"] is not None
    assert state["final_recommendation"].decision_status == "INVALID_INPUT"
    assert state["final_recommendation"].actions == []
    assert any("baseline_cost" in error for error in state["errors"])
    assert state["explanation"] is not None
    assert workflow_store.get(state["workflow_id"]) is not None
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.fallback_status == "INPUT_REJECTED"
    assert record.status == "INVALID_INPUT"


def test_domain_agent_failure_keeps_failed_incomplete_and_finalizes(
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
    statuses = _statuses(state)
    assert statuses["variance"] == "FAILED"
    assert statuses["ownership_tagging"] == "COMPLETED"
    assert statuses["budget_change"] == "COMPLETED"
    assert statuses["finops_decision"] == "COMPLETED"
    assert statuses["route_workflow_incomplete"] == "COMPLETED"
    assert statuses["llm_explanation"] == "COMPLETED"
    assert statuses["explanation_audit"] == "COMPLETED"
    assert any("Variance Agent failed" in error for error in state["errors"])
    assert any("R90_WORKFLOW_INCOMPLETE" in error for error in state["errors"])
    failed = [trace for trace in state["agent_outputs"] if trace.status == "FAILED"]
    assert len(failed) == 1
    assert failed[0].agent == "Variance Agent"
    assert state["final_recommendation"] is not None
    assert state["final_recommendation"].decision_status == "INCOMPLETE"
    assert state["final_recommendation"].actions == []
    assert state["explanation"] is not None
    assert workflow_store.get(state["workflow_id"]) is not None
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.fallback_status == "AGENT_FAILURE"
    assert record.status == "FAILED"
    assert record.errors == state["errors"]


def test_workflow_and_audit_stores_receive_completed_result(policy):
    workflow_store, audit_store = _isolated()
    context = run_workflow(
        SCENARIO_A.event,
        policy=policy,
        workflow_store=workflow_store,
        audit_store=audit_store,
    )

    stored = workflow_store.get(context.workflow_id)
    assert stored is not None
    assert stored.model_dump() == context.model_dump()
    record = audit_store.get(context.audit_reference)
    assert record is not None
    assert record.workflow_id == context.workflow_id
    assert record.agent_sequence == FIVE_AGENTS
    assert record.final_actions == ["OWNER_REVIEW"]
    assert record.fallback_status == "NONE"


def test_graph_routing_keeps_no_rag_vector_db_or_mcp():
    source = GRAPH_SOURCE.read_text(encoding="utf-8")
    assert "add_conditional_edges" in source
    assert "def evaluate_route" in source
    assert "def route_after_decision" in source
    assert "route_context" in source
    assert "llm_explanation" in source
    assert "ROUTE_ACTION_PRECEDENCE" not in source
    assert "MemorySaver" not in source
    assert "checkpointer" not in source
    assert set(workflow_graph.ROUTE_NODE_HANDLERS) == set(ROUTE_DESTINATIONS.values())

    drawn = WORKFLOW_GRAPH.get_graph()
    conditional = [edge for edge in drawn.edges if edge.conditional]
    assert len(conditional) == len(ROUTE_DESTINATIONS)
    assert all(edge.source == "finops_decision" for edge in conditional)

    requirements = REQUIREMENTS.read_text(encoding="utf-8").lower()
    for forbidden in (
        "openai",
        "anthropic",
        "google-generativeai",
        "langchain-openai",
        "langchain-google",
        "chromadb",
        "faiss",
        "pinecone",
        "qdrant",
        "mcp",
    ):
        assert forbidden not in requirements
