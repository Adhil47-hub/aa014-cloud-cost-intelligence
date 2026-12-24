"""Phase 2.3 tests: controlled, bounded, fallback-safe LLM enhancement.

All provider calls are mocked. No test needs a real API key or internet access.
The deterministic workflow remains the authority in every test.
"""

from __future__ import annotations

import json
import logging
from datetime import date

import pytest
from google.genai import errors
from pydantic import ValidationError

import app.services.llm_service as llm_service
import app.services.workflow_graph as workflow_graph
from app.config import FinOpsPolicy
from app.models.cost_event import CostEvent
from app.models.llm import LLMEnhancement, LLMExecutionMetadata
from app.services.audit_service import build_audit_record, record_audit
from app.services.explanation_service import build_explanation
from app.services.llm_service import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    SYSTEM_PROMPT,
    LLMSettings,
    enhance_explanation,
    load_llm_settings,
)
from app.services.sample_data import SCENARIOS
from app.services.stores import AuditStore, WorkflowStore
from app.services.workflow_graph import (
    NODE_EXPLANATION_AUDIT,
    NODE_LLM_EXPLANATION,
    context_from_state,
    run_workflow_graph,
)

FIVE_AGENTS = [
    "Cost Intake Agent",
    "Variance Agent",
    "Ownership & Tagging Agent",
    "Budget & Change Agent",
    "FinOps Decision Agent",
]

DETERMINISTIC_EXPLANATION_FIELDS = (
    "headline",
    "narrative",
    "rule_reasons",
    "evidence",
    "limitations",
    "guardrails",
)

VALID_CONTENT = {
    "summary": (
        "The deterministic route is multi_finding_path because tagging, budget "
        "and unexplained variance findings apply together."
    ),
    "reasons": [
        "R01 and R02 show the owner and required allocation tags are missing.",
        "R03 shows current spend is above the budget threshold.",
        "R04 shows a large unexplained cost increase without an approved change.",
    ],
    "investigation_summary": (
        "The existing follow-ups are a tagging fix, a budget escalation and an "
        "investigation of the unexplained spike. No operation was executed."
    ),
}

MULTI_FINDING_CONTENT = {
    "summary": (
        "The deterministic route is multi_finding_path because tagging, budget "
        "and unexplained variance findings apply together."
    ),
    "reasons": [
        "TAGGING_FIX applies because the owner and some required tags are missing.",
        "BUDGET_ESCALATION applies because spend is above the budget threshold.",
        "INVESTIGATE_SPIKE applies because the cost increase is large and unexplained.",
    ],
    "investigation_summary": (
        "The workflow keeps all three recommendations. The follow-ups are a "
        "tagging fix, a budget escalation and an investigation. No operation "
        "was executed."
    ),
}


def _isolated():
    return WorkflowStore(), AuditStore()


def _settings(**overrides) -> LLMSettings:
    env = {
        "LLM_ENABLED": "true",
        "LLM_PROVIDER": DEFAULT_PROVIDER,
        "LLM_MODEL": DEFAULT_MODEL,
        "LLM_API_KEY": "test-secret-key",
        "LLM_TIMEOUT": "30",
    }
    env.update(overrides)
    return load_llm_settings(env)


def _disabled_settings() -> LLMSettings:
    return _settings(LLM_ENABLED="false")


def _run(event, settings: LLMSettings, scenario_id: str | None = None):
    workflow_store, audit_store = _isolated()
    state = run_workflow_graph(
        event,
        policy=FinOpsPolicy(),
        scenario_id=scenario_id,
        workflow_store=workflow_store,
        audit_store=audit_store,
        llm_settings=settings,
    )
    return state, workflow_store, audit_store


def _mock_gemini(
    monkeypatch,
    content: str | None = None,
    *,
    exc: Exception | None = None,
    captured=None,
):
    def fake(*, api_key, model, system_instruction, evidence_text, timeout_seconds):
        if captured is not None:
            captured["api_key"] = api_key
            captured["model"] = model
            captured["system_instruction"] = system_instruction
            captured["evidence_text"] = evidence_text
            captured["timeout_seconds"] = timeout_seconds
        if exc is not None:
            raise exc
        return content

    monkeypatch.setattr(llm_service, "_generate_content", fake)


def _fail_provider(*args, **kwargs):
    raise AssertionError("provider must not be called")


def _api_error(code: int, status: str, *, reasons: list[str] | None = None):
    error: dict = {"code": code, "status": status, "message": "safe test error"}
    if reasons:
        error["details"] = [{"reason": reason} for reason in reasons]
    error_cls = errors.ServerError if code >= 500 else errors.ClientError
    return error_cls(code, {"error": error})


def _deterministic_explanation(explanation) -> dict:
    return {
        field: getattr(explanation, field)
        for field in DETERMINISTIC_EXPLANATION_FIELDS
    }


def _assert_deterministic_output_matches(actual_state, baseline_state):
    assert actual_state["status"] == baseline_state["status"]
    assert actual_state["errors"] == baseline_state["errors"]
    assert (
        actual_state["final_recommendation"].model_dump()
        == baseline_state["final_recommendation"].model_dump()
    )
    assert actual_state["route_selection"] == baseline_state["route_selection"]
    assert actual_state["route_context"] == baseline_state["route_context"]
    assert _deterministic_explanation(actual_state["explanation"]) == (
        _deterministic_explanation(baseline_state["explanation"])
    )


# --- Successful LLM enhancement --------------------------------------------


def test_valid_llm_output_enhances_explanation_without_changing_deterministic_fields(
    monkeypatch,
):
    captured: dict = {}
    _mock_gemini(monkeypatch, json.dumps(VALID_CONTENT), captured=captured)
    baseline_state, _, _ = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _disabled_settings(),
        "B_UNEXPLAINED_SPIKE",
    )
    state, workflow_store, audit_store = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _settings(),
        "B_UNEXPLAINED_SPIKE",
    )

    _assert_deterministic_output_matches(state, baseline_state)
    assert state["final_recommendation"].actions == ["INVESTIGATE_SPIKE"]
    assert state["final_recommendation"].triggered_rules == [
        "R04_LARGE_UNEXPLAINED_VARIANCE"
    ]
    assert state["final_recommendation"].priority == "HIGH"
    assert state["final_recommendation"].score == 75
    assert state["route_selection"]["route"] == "investigation_path"

    explanation = state["explanation"]
    llm = explanation.llm
    assert llm is not None
    assert llm.status == "SUCCESS"
    assert llm.llm_used is True
    assert llm.fallback_used is False
    assert llm.validation_status == "PASSED"
    assert llm.error_category is None
    assert llm.provider == "gemini"
    assert llm.model == DEFAULT_MODEL
    assert llm.duration_ms >= 0
    assert llm.content is not None
    assert llm.content.summary == VALID_CONTENT["summary"]
    assert llm.content.reasons == VALID_CONTENT["reasons"]
    assert llm.content.investigation_summary == VALID_CONTENT["investigation_summary"]

    trace_nodes = [entry["node"] for entry in state["graph_trace"]]
    assert trace_nodes[-3:] == [
        "route_investigation",
        NODE_LLM_EXPLANATION,
        NODE_EXPLANATION_AUDIT,
    ]
    llm_trace = next(
        entry for entry in state["graph_trace"] if entry["node"] == NODE_LLM_EXPLANATION
    )
    assert llm_trace["status"] == "COMPLETED"
    assert "LLM explanation status SUCCESS" in llm_trace["summary"]
    assert "provider gemini" in llm_trace["summary"]

    # Provider contract: Gemini SDK call with exact model and bounded evidence.
    assert captured["api_key"] == "test-secret-key"
    assert captured["model"] == DEFAULT_MODEL
    assert captured["timeout_seconds"] == 30.0
    assert captured["system_instruction"] == SYSTEM_PROMPT
    assert "Do not add, remove or change rules" in captured["system_instruction"]
    assert "test-secret-key" not in captured["system_instruction"]
    assert "test-secret-key" not in captured["evidence_text"]

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.status == "COMPLETED"
    assert record.fallback_status == "NONE"
    assert record.final_actions == ["INVESTIGATE_SPIKE"]
    assert record.llm is not None
    assert record.llm.model_dump() == llm.model_dump(exclude={"content"})
    assert record.llm.status == "SUCCESS"
    assert "content" not in record.model_dump(mode="json")["llm"]

    stored = workflow_store.get(state["workflow_id"])
    assert stored is not None
    assert stored.explanation is not None
    assert stored.explanation.llm is not None
    assert stored.explanation.llm.status == "SUCCESS"
    assert [trace.agent for trace in state["agent_outputs"]] == FIVE_AGENTS


def test_generate_content_uses_google_genai_sdk_contract(monkeypatch):
    captured: dict = {}

    class FakeResponse:
        text = json.dumps(VALID_CONTENT)

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            return FakeResponse()

    class FakeClient:
        def __init__(self, *, api_key, http_options):
            captured["api_key"] = api_key
            captured["http_options"] = http_options
            self.models = FakeModels()

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr(llm_service.genai, "Client", FakeClient)
    baseline_state, _, _ = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _disabled_settings(),
        "B_UNEXPLAINED_SPIKE",
    )
    state, _, _ = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _settings(),
        "B_UNEXPLAINED_SPIKE",
    )

    _assert_deterministic_output_matches(state, baseline_state)
    config = captured["config"]
    assert captured["api_key"] == "test-secret-key"
    assert captured["http_options"].timeout == 30000
    assert captured["http_options"].retry_options.attempts == 1
    assert captured["model"] == DEFAULT_MODEL
    assert config.system_instruction == SYSTEM_PROMPT
    assert config.temperature == 0.2
    assert config.max_output_tokens == 900
    assert config.response_mime_type == "application/json"
    schema = config.response_json_schema
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "summary",
        "reasons",
        "investigation_summary",
    }
    assert captured["closed"] is True
    assert "test-secret-key" not in captured["contents"]
    assert "test-secret-key" not in config.system_instruction
    assert state["explanation"].llm.status == "SUCCESS"


def test_prompt_is_bounded_and_contains_only_structured_deterministic_evidence(
    monkeypatch,
):
    captured: dict = {}
    _mock_gemini(monkeypatch, json.dumps(MULTI_FINDING_CONTENT), captured=captured)
    state, _, _ = _run(
        SCENARIOS["D_SIMULTANEOUS_FINDINGS"].event,
        _settings(),
        "D_SIMULTANEOUS_FINDINGS",
    )

    evidence_text = captured["evidence_text"]
    user_payload = json.loads(evidence_text)
    assert set(user_payload) == {
        "resource",
        "route",
        "decision",
        "findings",
        "follow_ups",
        "limitations",
        "errors",
    }
    assert "graph_trace" not in evidence_text
    assert "route_selection" not in evidence_text
    assert "route_context" not in evidence_text
    assert "agent_outputs" not in evidence_text

    assert user_payload["route"]["condition"] == "MULTI_FINDING"
    assert user_payload["route"]["route"] == "multi_finding_path"
    decision = user_payload["decision"]
    assert decision["actions"] == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert decision["triggered_rules"] == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert decision["priority"] == "HIGH"
    assert decision["score"] == 95
    assert len(decision["evidence"]) == 9
    assert [item["rule_id"] for item in decision["triggered_rule_details"]] == [
        "R01_OWNER_MISSING",
        "R02_REQUIRED_TAGS_MISSING",
        "R03_BUDGET_THRESHOLD_BREACH",
        "R04_LARGE_UNEXPLAINED_VARIANCE",
    ]
    assert [item["action"] for item in user_payload["follow_ups"]] == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert user_payload["limitations"]
    assert state["explanation"].llm.status == "SUCCESS"


def test_scenario_d_with_simultaneous_recommendations_keeps_all_outputs_on_success(
    monkeypatch,
):
    _mock_gemini(monkeypatch, json.dumps(MULTI_FINDING_CONTENT))
    baseline_state, _, _ = _run(
        SCENARIOS["D_SIMULTANEOUS_FINDINGS"].event,
        _disabled_settings(),
        "D_SIMULTANEOUS_FINDINGS",
    )
    state, _, audit_store = _run(
        SCENARIOS["D_SIMULTANEOUS_FINDINGS"].event,
        _settings(),
        "D_SIMULTANEOUS_FINDINGS",
    )

    _assert_deterministic_output_matches(state, baseline_state)
    decision = state["final_recommendation"]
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
    assert state["route_selection"]["route"] == "multi_finding_path"
    assert len(state["route_context"]["follow_ups"]) == 3
    assert state["explanation"].headline == (
        "3 recommendations for res-legacy-report-02: "
        "TAGGING_FIX, BUDGET_ESCALATION, INVESTIGATE_SPIKE."
    )
    assert state["explanation"].llm.status == "SUCCESS"
    assert state["explanation"].llm.content is not None
    assert state["explanation"].llm.content.summary == MULTI_FINDING_CONTENT["summary"]
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.final_actions == decision.actions
    assert record.llm is not None
    assert record.llm.status == "SUCCESS"
    assert record.llm.validation_status == "PASSED"


def test_fenced_json_output_is_accepted_and_validated(monkeypatch):
    fenced = "```json\n" + json.dumps(VALID_CONTENT) + "\n```"
    _mock_gemini(monkeypatch, fenced)
    state, _, _ = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _settings(),
        "B_UNEXPLAINED_SPIKE",
    )
    assert state["explanation"].llm.status == "SUCCESS"
    assert state["explanation"].llm.content.summary == VALID_CONTENT["summary"]


# --- Provider failures and deterministic fallback --------------------------


@pytest.mark.parametrize(
    ("failure", "expected_status", "expected_category"),
    [
        (TimeoutError("timeout"), "UNAVAILABLE", "TIMEOUT"),
        (ConnectionError("connection refused"), "UNAVAILABLE", "PROVIDER_UNAVAILABLE"),
        (_api_error(503, "UNAVAILABLE"), "UNAVAILABLE", "PROVIDER_UNAVAILABLE"),
        (_api_error(500, "INTERNAL"), "UNAVAILABLE", "PROVIDER_UNAVAILABLE"),
        (_api_error(401, "UNAUTHENTICATED"), "FAILED", "AUTH_ERROR"),
        (_api_error(403, "PERMISSION_DENIED"), "FAILED", "AUTH_ERROR"),
        (
            _api_error(400, "INVALID_ARGUMENT", reasons=["API_KEY_INVALID"]),
            "FAILED",
            "AUTH_ERROR",
        ),
        (
            _api_error(429, "RESOURCE_EXHAUSTED", reasons=["RATE_LIMIT_EXCEEDED"]),
            "FAILED",
            "RATE_LIMITED",
        ),
        (
            _api_error(429, "RESOURCE_EXHAUSTED", reasons=["QUOTA_EXHAUSTED"]),
            "FAILED",
            "RATE_LIMITED",
        ),
        (_api_error(404, "NOT_FOUND"), "FAILED", "PROVIDER_ERROR"),
        (_api_error(400, "INVALID_ARGUMENT"), "FAILED", "PROVIDER_ERROR"),
        (RuntimeError("unexpected provider error"), "FAILED", "PROVIDER_ERROR"),
    ],
)
def test_provider_failures_preserve_deterministic_explanation(
    monkeypatch, failure, expected_status, expected_category
):
    _mock_gemini(monkeypatch, exc=failure)

    baseline_state, _, _ = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _disabled_settings(),
        "B_UNEXPLAINED_SPIKE",
    )
    state, _, audit_store = _run(
        SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
        _settings(),
        "B_UNEXPLAINED_SPIKE",
    )

    _assert_deterministic_output_matches(state, baseline_state)
    assert state["status"] == "COMPLETED"
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == expected_status
    assert llm.error_category == expected_category
    assert llm.llm_used is False
    assert llm.fallback_used is True
    assert llm.validation_status == "NOT_RUN"
    assert llm.content is None
    assert llm.provider == "gemini"
    assert llm.model == DEFAULT_MODEL
    assert llm.duration_ms >= 0

    llm_trace = next(
        entry for entry in state["graph_trace"] if entry["node"] == NODE_LLM_EXPLANATION
    )
    assert llm_trace["status"] == "COMPLETED"
    assert f"LLM explanation status {expected_status}" in llm_trace["summary"]
    assert f"fallback_used=True" in llm_trace["summary"]

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.status == "COMPLETED"
    assert record.fallback_status == "NONE"
    assert record.errors == []
    assert record.llm is not None
    assert record.llm.status == expected_status
    assert record.llm.error_category == expected_category
    assert record.llm.fallback_used is True
    assert record.llm.llm_used is False


@pytest.mark.parametrize(
    ("content", "expected_category"),
    [
        ("", "EMPTY_RESPONSE"),
        ("   \n ", "EMPTY_RESPONSE"),
        ("{not json", "MALFORMED_JSON"),
        ("not json at all", "MALFORMED_JSON"),
        (json.dumps({"summary": "only a summary"}), "INVALID_STRUCTURE"),
        (
            json.dumps({**VALID_CONTENT, "unexpected": "extra field"}),
            "INVALID_STRUCTURE",
        ),
        (json.dumps({**VALID_CONTENT, "summary": "a" * 1201}), "INVALID_STRUCTURE"),
        (
            json.dumps({**VALID_CONTENT, "reasons": ["ok"] * 7}),
            "INVALID_STRUCTURE",
        ),
        (
            json.dumps({**VALID_CONTENT, "reasons": ["ok", "   "]}),
            "INVALID_STRUCTURE",
        ),
        (
            json.dumps({**VALID_CONTENT, "reasons": "not a list"}),
            "INVALID_STRUCTURE",
        ),
        (json.dumps([VALID_CONTENT]), "INVALID_STRUCTURE"),
    ],
)
def test_invalid_model_output_uses_explicit_fallback(
    monkeypatch, content, expected_category
):
    _mock_gemini(monkeypatch, content)
    baseline_state, _, _ = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _disabled_settings(),
        "A_EXPECTED_GROWTH",
    )
    state, _, audit_store = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _settings(),
        "A_EXPECTED_GROWTH",
    )

    _assert_deterministic_output_matches(state, baseline_state)
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "INVALID_OUTPUT"
    assert llm.validation_status == "FAILED"
    assert llm.error_category == expected_category
    assert llm.llm_used is False
    assert llm.fallback_used is True
    assert llm.content is None
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.llm is not None
    assert record.llm.status == "INVALID_OUTPUT"
    assert record.llm.validation_status == "FAILED"
    assert record.llm.error_category == expected_category
    assert record.status == "COMPLETED"
    assert record.fallback_status == "NONE"


@pytest.mark.parametrize("content", [None, "", "   \n "])
def test_empty_response_is_safe_fallback(monkeypatch, content):
    _mock_gemini(monkeypatch, content)
    state, _, _ = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _settings(),
        "A_EXPECTED_GROWTH",
    )
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "INVALID_OUTPUT"
    assert llm.validation_status == "FAILED"
    assert llm.fallback_used is True
    assert llm.llm_used is False
    assert llm.content is None
    assert llm.error_category == "EMPTY_RESPONSE"
    assert state["status"] == "COMPLETED"
    assert state["final_recommendation"].actions == ["OWNER_REVIEW"]


# --- Disabled and configuration handling ----------------------------------


def test_disabled_llm_is_explicit_and_never_calls_the_provider(monkeypatch):
    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called when LLM is disabled")

    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    state, _, audit_store = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _disabled_settings(),
        "A_EXPECTED_GROWTH",
    )
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "DISABLED"
    assert llm.llm_used is False
    assert llm.fallback_used is False
    assert llm.validation_status == "NOT_RUN"
    assert llm.error_category is None
    assert llm.content is None
    assert llm.provider == "gemini"
    assert llm.model == DEFAULT_MODEL
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.llm is not None
    assert record.llm.status == "DISABLED"
    assert record.status == "COMPLETED"
    assert record.fallback_status == "NONE"


@pytest.mark.parametrize(
    ("overrides", "expected_category"),
    [
        ({"LLM_API_KEY": ""}, "MISSING_API_KEY"),
        ({"LLM_API_KEY": None}, "MISSING_API_KEY"),
        ({"LLM_PROVIDER": "other"}, "UNSUPPORTED_PROVIDER"),
    ],
)
def test_configuration_errors_use_fallback_without_a_provider_call(
    monkeypatch, overrides, expected_category
):
    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called on configuration error")

    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    state, _, _ = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _settings(**overrides),
        "A_EXPECTED_GROWTH",
    )
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "FAILED"
    assert llm.error_category == expected_category
    assert llm.llm_used is False
    assert llm.fallback_used is True
    assert llm.validation_status == "NOT_RUN"
    assert llm.content is None
    assert state["explanation"].headline == (
        "1 recommendation for res-prod-api-01: OWNER_REVIEW."
    )


def test_empty_model_in_direct_settings_uses_fallback_without_a_provider_call(
    monkeypatch,
):
    from pydantic import SecretStr

    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called without a model")

    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    enhancement = enhance_explanation(
        {"route": None},
        settings=LLMSettings(
            enabled=True,
            provider=DEFAULT_PROVIDER,
            model="",
            api_key=SecretStr("key"),
            timeout_seconds=30.0,
        ),
    )
    assert enhancement.status == "FAILED"
    assert enhancement.error_category == "MISSING_MODEL"
    assert enhancement.fallback_used is True
    assert enhancement.content is None


def test_load_llm_settings_defaults_and_parsing():
    defaults = load_llm_settings({})
    assert defaults.enabled is False
    assert defaults.provider == "gemini"
    assert defaults.model == "gemini-3.5-flash-lite"
    assert defaults.timeout_seconds == 30.0
    assert defaults.api_key is None

    parsed = load_llm_settings(
        {
            "LLM_ENABLED": "TRUE",
            "LLM_PROVIDER": "gemini",
            "LLM_MODEL": "gemini-3.5-flash-lite",
            "LLM_API_KEY": "super-secret-value",
            "LLM_TIMEOUT": "12.5",
        }
    )
    assert parsed.enabled is True
    assert parsed.model == "gemini-3.5-flash-lite"
    assert parsed.timeout_seconds == 12.5
    assert parsed.api_key is not None
    assert parsed.api_key.get_secret_value() == "super-secret-value"
    assert "super-secret-value" not in repr(parsed)
    assert "super-secret-value" not in str(parsed)

    # Invalid or out-of-range timeout falls back to the safe default.
    assert load_llm_settings({"LLM_TIMEOUT": "abc"}).timeout_seconds == 30.0
    assert load_llm_settings({"LLM_TIMEOUT": "-1"}).timeout_seconds == 30.0
    assert load_llm_settings({"LLM_TIMEOUT": "999"}).timeout_seconds == 30.0
    assert load_llm_settings({"LLM_ENABLED": "false"}).enabled is False


def test_enhance_explanation_returns_metadata_for_direct_callers():
    enhancement = enhance_explanation({"route": None}, settings=_disabled_settings())
    assert enhancement.status == "DISABLED"
    assert enhancement.llm_used is False
    assert enhancement.content is None
    assert isinstance(enhancement.model_dump(), dict)


# --- Failure paths and ambiguous deterministic findings -------------------


def test_invalid_input_skips_llm_without_provider_call_and_records_audit(
    monkeypatch,
):
    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called for rejected input")

    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    invalid_event = CostEvent(
        resource_id="res-test-01",
        resource_name="test-vm",
        resource_type="Compute",
        cost_period_start=date(2026, 11, 1),
        cost_period_end=date(2026, 11, 30),
        baseline_cost=0,
        current_cost=10_200,
        budget_threshold=20_000,
        owner="platform-team",
        tags={
            "environment": "production",
            "team": "platform-team",
            "cost_center": "CC-100",
        },
        planned_change=False,
    )
    baseline_state, _, _ = _run(invalid_event, _disabled_settings())
    state, _, audit_store = _run(invalid_event, _settings())

    _assert_deterministic_output_matches(state, baseline_state)
    assert state["status"] == "INVALID_INPUT"
    assert state["final_recommendation"].decision_status == "INVALID_INPUT"
    assert state["final_recommendation"].actions == []
    assert state["route_selection"]["route"] == "input_rejected"
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "SKIPPED"
    assert llm.llm_used is False
    assert llm.fallback_used is False
    assert llm.validation_status == "NOT_RUN"
    assert llm.error_category is None
    assert llm.content is None
    llm_trace = next(
        entry for entry in state["graph_trace"] if entry["node"] == NODE_LLM_EXPLANATION
    )
    assert llm_trace["status"] == "COMPLETED"
    assert "LLM explanation status SKIPPED" in llm_trace["summary"]
    assert "fallback_used=False" in llm_trace["summary"]
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.status == "INVALID_INPUT"
    assert record.fallback_status == "INPUT_REJECTED"
    assert record.final_actions == []
    assert record.llm is not None
    assert record.llm.status == "SKIPPED"
    assert record.llm.llm_used is False
    assert record.llm.fallback_used is False
    assert record.llm.validation_status == "NOT_RUN"
    assert record.llm.error_category is None


def test_decision_agent_failure_skips_llm_without_provider_call(
    monkeypatch, make_event
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated decision failure")

    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called after decision failure")

    monkeypatch.setattr(workflow_graph, "run_finops_decision", boom)
    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    state, workflow_store, audit_store = _run(make_event(), _settings())

    assert state["status"] == "FAILED"
    assert state["final_recommendation"] is None
    assert state["route_selection"]["route"] == "workflow_incomplete"
    assert state["explanation"].headline == (
        "No recommendation is available for this workflow."
    )
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "SKIPPED"
    assert llm.llm_used is False
    assert llm.fallback_used is False
    assert llm.validation_status == "NOT_RUN"
    assert llm.error_category is None
    assert llm.content is None
    trace_statuses = {entry["node"]: entry["status"] for entry in state["graph_trace"]}
    assert trace_statuses["finops_decision"] == "FAILED"
    assert trace_statuses[NODE_LLM_EXPLANATION] == "COMPLETED"
    assert trace_statuses[NODE_EXPLANATION_AUDIT] == "COMPLETED"
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.status == "FAILED"
    assert record.fallback_status == "AGENT_FAILURE"
    assert record.final_actions == []
    assert record.llm is not None
    assert record.llm.status == "SKIPPED"
    assert record.llm.llm_used is False
    assert record.llm.fallback_used is False
    assert record.route is not None
    assert record.route.route == "workflow_incomplete"
    assert workflow_store.get(state["workflow_id"]) is not None


def test_domain_agent_failure_skips_llm_without_provider_call(
    monkeypatch, make_event
):
    def boom(*args, **kwargs):
        raise RuntimeError("simulated variance failure")

    def fail_http(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("provider must not be called after agent failure")

    monkeypatch.setattr(workflow_graph, "run_variance_analysis", boom)
    monkeypatch.setattr(llm_service, "_generate_content", _fail_provider)
    state, _, audit_store = _run(make_event(), _settings())

    assert state["status"] == "FAILED"
    assert state["final_recommendation"].decision_status == "INCOMPLETE"
    assert state["route_selection"]["route"] == "workflow_incomplete"
    assert state["explanation"].headline == (
        "Workflow incomplete. No review recommendation was produced."
    )
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "SKIPPED"
    assert llm.llm_used is False
    assert llm.fallback_used is False
    assert llm.validation_status == "NOT_RUN"
    assert llm.error_category is None
    assert llm.content is None
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.status == "FAILED"
    assert record.fallback_status == "AGENT_FAILURE"
    assert record.llm is not None
    assert record.llm.status == "SKIPPED"


# --- Audit, trace and secret safety ---------------------------------------


def test_llm_metadata_is_traceable_and_secrets_never_leak(monkeypatch, caplog):
    secret = "test-secret-key-do-not-log-123456"
    captured: dict = {}
    _mock_gemini(monkeypatch, json.dumps(VALID_CONTENT), captured=captured)
    with caplog.at_level(
        logging.INFO, logger="app.services.llm_service"
    ), caplog.at_level(logging.INFO, logger="app.services.workflow_graph"):
        state, _, audit_store = _run(
            SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
            _settings(LLM_API_KEY=secret),
            "B_UNEXPLAINED_SPIKE",
        )

    assert captured["api_key"] == secret
    assert secret not in caplog.text
    assert "Authorization" not in caplog.text
    assert "messages" not in caplog.text

    context = context_from_state(state)
    context_json = json.dumps(context.model_dump(mode="json"))
    assert secret not in context_json
    assert "choices" not in context_json

    record = audit_store.get(state["audit_reference"])
    assert record is not None
    record_json = json.dumps(record.model_dump(mode="json"))
    assert secret not in record_json
    assert "choices" not in record_json
    assert "messages" not in record_json
    assert "Do not recalculate" not in record_json
    assert set(record.llm.model_dump()) == {
        "llm_used",
        "provider",
        "model",
        "status",
        "fallback_used",
        "validation_status",
        "duration_ms",
        "error_category",
    }
    assert record.llm.llm_used is True
    assert record.llm.status == "SUCCESS"
    assert record.llm.provider == "gemini"
    assert record.llm.model == DEFAULT_MODEL
    assert record.llm.fallback_used is False
    assert record.llm.validation_status == "PASSED"
    assert record.llm.error_category is None
    assert record.llm.duration_ms >= 0
    assert any(
        "llm_explanation status=SUCCESS" in message
        for message in (entry.getMessage() for entry in caplog.records)
    )


def test_audit_and_explanation_extensions_are_backward_compatible(policy, make_event):
    from tests.helpers import make_context
    from app.agents.finops_decision_agent import run_finops_decision

    context = make_context(make_event(), policy)
    context.final_recommendation = run_finops_decision(context, policy)
    explanation = build_explanation(context)
    assert explanation.llm is None
    context.explanation = explanation
    record = build_audit_record(context, policy)
    assert record.llm is None
    assert record.route is None

    store = AuditStore()
    stored = record_audit(context, policy, store)
    assert stored.llm is None
    assert store.get(stored.audit_id) is not None

    state, _, audit_store = _run(
        SCENARIOS["A_EXPECTED_GROWTH"].event,
        _disabled_settings(),
        "A_EXPECTED_GROWTH",
    )
    routed_record = audit_store.get(state["audit_reference"])
    assert routed_record is not None
    assert routed_record.llm is not None
    assert routed_record.llm.status == "DISABLED"
    assert routed_record.route is not None
    assert routed_record.route.route == "normal_review_path"
    # Deterministic audit summary still uses the deterministic headline only.
    assert routed_record.explanation_summary == state["explanation"].headline


def test_valid_no_action_still_calls_provider_and_enhances(monkeypatch):
    no_action_content = {
        "summary": (
            "The deterministic route is normal_review_path with NO_ACTION "
            "because no finding applies."
        ),
        "reasons": ["R07 records that no finding applies."],
        "investigation_summary": (
            "No follow-up investigation applies. No operation was executed."
        ),
    }
    captured: dict = {}
    _mock_gemini(monkeypatch, json.dumps(no_action_content), captured=captured)
    state, _, audit_store = _run(
        SCENARIOS["E_NO_ACTION"].event,
        _settings(),
        "E_NO_ACTION",
    )

    assert captured["model"] == DEFAULT_MODEL
    assert captured["api_key"] == "test-secret-key"
    decision = state["final_recommendation"]
    assert decision.actions == ["NO_ACTION"]
    assert decision.triggered_rules == ["R07_NO_FINDINGS"]
    assert decision.priority == "LOW"
    assert decision.score == 15
    assert state["route_selection"]["route"] == "normal_review_path"
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "SUCCESS"
    assert llm.llm_used is True
    assert llm.fallback_used is False
    assert llm.validation_status == "PASSED"
    assert llm.content is not None
    assert llm.content.summary == no_action_content["summary"]
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.llm is not None
    assert record.llm.status == "SUCCESS"
    assert record.llm.validation_status == "PASSED"


# --- Metadata invariant validation ----------------------------------------


def _metadata_flags(status: str) -> dict:
    if status == "SUCCESS":
        return {
            "status": "SUCCESS",
            "llm_used": True,
            "fallback_used": False,
            "validation_status": "PASSED",
            "error_category": None,
        }
    if status in ("DISABLED", "SKIPPED"):
        return {
            "status": status,
            "llm_used": False,
            "fallback_used": False,
            "validation_status": "NOT_RUN",
            "error_category": None,
        }
    if status == "INVALID_OUTPUT":
        return {
            "status": status,
            "llm_used": False,
            "fallback_used": True,
            "validation_status": "FAILED",
            "error_category": "MALFORMED_JSON",
        }
    return {
        "status": status,
        "llm_used": False,
        "fallback_used": True,
        "validation_status": "NOT_RUN",
        "error_category": "PROVIDER_ERROR",
    }


def _metadata_base(status: str) -> dict:
    return {
        "provider": DEFAULT_PROVIDER,
        "model": DEFAULT_MODEL,
        "duration_ms": 1.0,
        **_metadata_flags(status),
    }


def test_metadata_validator_accepts_all_legitimate_states():
    for status in (
        "SUCCESS",
        "DISABLED",
        "SKIPPED",
        "UNAVAILABLE",
        "FAILED",
        "INVALID_OUTPUT",
    ):
        metadata = LLMExecutionMetadata(**_metadata_base(status))
        assert metadata.status == status

    success = LLMEnhancement(
        **_metadata_base("SUCCESS"), content=VALID_CONTENT
    )
    assert success.content is not None
    for status in ("DISABLED", "SKIPPED", "UNAVAILABLE", "FAILED", "INVALID_OUTPUT"):
        enhancement = LLMEnhancement(**{**_metadata_base(status), "content": None})
        assert enhancement.status == status
        assert enhancement.content is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"llm_used": False},
        {"fallback_used": True},
        {"validation_status": "NOT_RUN"},
        {"validation_status": "FAILED"},
        {"error_category": "PROVIDER_ERROR"},
    ],
)
def test_success_metadata_rejects_inconsistent_flags(overrides):
    payload = {**_metadata_base("SUCCESS"), **overrides}
    with pytest.raises(ValidationError):
        LLMExecutionMetadata(**payload)


@pytest.mark.parametrize("status", ["DISABLED", "SKIPPED"])
@pytest.mark.parametrize(
    "overrides",
    [
        {"llm_used": True},
        {"fallback_used": True},
        {"validation_status": "PASSED"},
        {"validation_status": "FAILED"},
        {"error_category": "PROVIDER_ERROR"},
    ],
)
def test_disabled_and_skipped_metadata_reject_inconsistent_flags(status, overrides):
    payload = {**_metadata_base(status), **overrides}
    with pytest.raises(ValidationError):
        LLMExecutionMetadata(**payload)


@pytest.mark.parametrize("status", ["UNAVAILABLE", "FAILED", "INVALID_OUTPUT"])
@pytest.mark.parametrize(
    "overrides",
    [
        {"llm_used": True},
        {"fallback_used": False},
        {"validation_status": "PASSED"},
        {"error_category": None},
    ],
)
def test_failure_metadata_rejects_inconsistent_flags(status, overrides):
    payload = {**_metadata_base(status), **overrides}
    with pytest.raises(ValidationError):
        LLMExecutionMetadata(**payload)


@pytest.mark.parametrize(
    ("status", "validation_status"),
    [
        ("UNAVAILABLE", "FAILED"),
        ("FAILED", "FAILED"),
        ("INVALID_OUTPUT", "NOT_RUN"),
    ],
)
def test_failure_validation_status_matches_validation_attempt(
    status, validation_status
):
    payload = {**_metadata_base(status), "validation_status": validation_status}
    with pytest.raises(ValidationError):
        LLMExecutionMetadata(**payload)


def test_unknown_error_category_is_rejected():
    payload = {**_metadata_base("FAILED"), "error_category": "RAW_PROVIDER_TEXT"}
    with pytest.raises(ValidationError):
        LLMExecutionMetadata(**payload)


def test_enhancement_requires_content_only_for_success():
    with pytest.raises(ValidationError):
        LLMEnhancement(**_metadata_base("SUCCESS"), content=None)
    for status in ("DISABLED", "SKIPPED", "UNAVAILABLE", "FAILED", "INVALID_OUTPUT"):
        with pytest.raises(ValidationError):
            LLMEnhancement(**_metadata_base(status), content=VALID_CONTENT)


# --- Safe unexpected-error logging ----------------------------------------


def test_unexpected_exception_does_not_log_raw_message_or_secret(
    monkeypatch, caplog
):
    fake_secret = "fake-secret-value-987654321"

    def boom(*args, **kwargs):
        raise RuntimeError(f"unexpected provider failure with {fake_secret}")

    monkeypatch.setattr(workflow_graph, "enhance_explanation", boom)
    with caplog.at_level(
        logging.ERROR, logger="app.services.workflow_graph"
    ), caplog.at_level(logging.INFO, logger="app.services.llm_service"):
        state, _, audit_store = _run(
            SCENARIOS["B_UNEXPLAINED_SPIKE"].event,
            _settings(LLM_API_KEY=fake_secret),
            "B_UNEXPLAINED_SPIKE",
        )

    assert fake_secret not in caplog.text
    assert "unexpected provider failure" not in caplog.text
    assert "error_type=RuntimeError" in caplog.text
    llm = state["explanation"].llm
    assert llm is not None
    assert llm.status == "FAILED"
    assert llm.llm_used is False
    assert llm.fallback_used is True
    assert llm.validation_status == "NOT_RUN"
    assert llm.error_category == "UNEXPECTED_ERROR"
    assert llm.content is None
    assert state["explanation"].headline == (
        "1 recommendation for res-data-lake-07: INVESTIGATE_SPIKE."
    )
    record = audit_store.get(state["audit_reference"])
    assert record is not None
    assert record.llm is not None
    assert record.llm.status == "FAILED"
    assert record.llm.error_category == "UNEXPECTED_ERROR"
    assert fake_secret not in json.dumps(record.model_dump(mode="json"))
    assert fake_secret not in json.dumps(state["explanation"].model_dump(mode="json"))
