from datetime import date

from app.services.sample_data import SCENARIO_A


def test_health_and_root(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    root = client.get("/")
    assert root.status_code == 200
    assert "AA014" in root.json()["service"]


def test_policy_endpoint(client):
    response = client.get("/api/policy")

    assert response.status_code == 200
    body = response.json()
    assert body["high_variance_percent"] == 50.0
    assert body["required_tags"] == ["environment", "team", "cost_center"]


def test_anomaly_catalogue(client):
    response = client.get("/api/anomalies")

    assert response.status_code == 200
    anomalies = response.json()
    assert len(anomalies) == 6
    first = anomalies[0]
    assert first["resource_id"] == "res-prod-api-01"
    assert first["history"]
    assert first["event"]["current_cost"] == 120000

    missing = client.get("/api/anomalies/does-not-exist")
    assert missing.status_code == 404


def test_scenarios_endpoint(client):
    response = client.get("/api/scenarios")

    assert response.status_code == 200
    scenario_ids = [scenario["scenario_id"] for scenario in response.json()]
    assert "A_EXPECTED_GROWTH" in scenario_ids
    assert "B_UNEXPLAINED_SPIKE" in scenario_ids
    assert "C_BUDGET_BREACH" in scenario_ids


def test_run_scenario_endpoint(client):
    response = client.post("/api/scenarios/D_SIMULTANEOUS_FINDINGS/run")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert body["final_recommendation"]["actions"] == [
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
    ]
    assert len(body["agent_outputs"]) == 5
    assert body["audit_reference"].startswith("AUD-WF-")
    assert body["explanation"]["headline"]

    unknown = client.post("/api/scenarios/NOPE/run")
    assert unknown.status_code == 404


def test_submit_custom_workflow_and_read_it_back(client):
    payload = SCENARIO_A.event.model_dump(mode="json")
    payload["resource_id"] = "res-custom-99"
    payload["baseline_cost"] = 10_000
    payload["current_cost"] = 26_000
    payload["budget_threshold"] = 50_000
    payload["planned_change"] = False
    payload["change_reference"] = None
    payload["change_note"] = None

    created = client.post("/api/workflows", json=payload)
    assert created.status_code == 201
    body = created.json()
    workflow_id = body["workflow_id"]
    assert body["status"] == "COMPLETED"
    assert body["final_recommendation"]["actions"] == ["INVESTIGATE_SPIKE"]

    fetched = client.get(f"/api/workflows/{workflow_id}")
    assert fetched.status_code == 200
    assert fetched.json()["final_recommendation"]["actions"] == ["INVESTIGATE_SPIKE"]

    listed = client.get("/api/workflows")
    assert listed.status_code == 200
    assert listed.json()[0]["workflow_id"] == workflow_id

    assert client.get("/api/workflows/WF-UNKNOWN").status_code == 404


def test_invalid_input_is_rejected_at_the_api_boundary(client):
    payload = SCENARIO_A.event.model_dump(mode="json")
    payload["current_cost"] = -5

    response = client.post("/api/workflows", json=payload)
    assert response.status_code == 422


def test_invalid_cost_period_runs_a_rejected_workflow(client):
    payload = SCENARIO_A.event.model_dump(mode="json")
    payload["cost_period_start"] = date(2026, 11, 30).isoformat()
    payload["cost_period_end"] = date(2026, 11, 1).isoformat()

    response = client.post("/api/workflows", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "INVALID_INPUT"
    assert body["final_recommendation"]["decision_status"] == "INVALID_INPUT"
    assert body["final_recommendation"]["actions"] == []


def test_audit_endpoints(client):
    created = client.post("/api/scenarios/A_EXPECTED_GROWTH/run").json()
    audit_reference = created["audit_reference"]

    record = client.get(f"/api/audit/{audit_reference}")
    assert record.status_code == 200
    assert record.json()["workflow_id"] == created["workflow_id"]

    listed = client.get("/api/audit")
    assert listed.status_code == 200
    assert listed.json()[0]["audit_id"] == audit_reference

    assert client.get("/api/audit/AUD-UNKNOWN").status_code == 404


def test_openapi_schema_is_available(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/workflows" in paths
    assert "/api/scenarios/{scenario_id}/run" in paths
