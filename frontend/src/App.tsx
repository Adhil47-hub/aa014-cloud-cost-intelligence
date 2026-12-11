import { useCallback, useEffect, useState } from "react";

import { api } from "./api";
import { AnomalyDetail } from "./components/AnomalyDetail";
import { AnomalyList } from "./components/AnomalyList";
import { AuditTrail } from "./components/AuditTrail";
import { BudgetPanel } from "./components/BudgetPanel";
import { EventForm } from "./components/EventForm";
import { OwnershipPanel } from "./components/OwnershipPanel";
import { ReviewResult } from "./components/ReviewResult";
import type {
  AnomalyRecord,
  AuditRecord,
  CostEvent,
  FinOpsPolicy,
  ScenarioSummary,
  WorkflowContext,
} from "./types";

export default function App() {
  const [anomalies, setAnomalies] = useState<AnomalyRecord[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [policy, setPolicy] = useState<FinOpsPolicy | null>(null);
  const [auditRecords, setAuditRecords] = useState<AuditRecord[]>([]);
  const [selectedResourceId, setSelectedResourceId] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowContext | null>(null);
  const [selectedAuditId, setSelectedAuditId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);

  const refreshAudit = useCallback(async () => {
    try {
      setAuditRecords(await api.auditRecords());
    } catch {
      /* the main error banner already reports API problems */
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [anomalyList, scenarioList, policyValue] = await Promise.all([
          api.anomalies(),
          api.scenarios(),
          api.policy(),
        ]);
        if (cancelled) {
          return;
        }
        setAnomalies(anomalyList);
        setScenarios(scenarioList);
        setPolicy(policyValue);
        setSelectedResourceId(anomalyList[0]?.resource_id ?? null);
        setOnline(true);
      } catch (loadError) {
        if (!cancelled) {
          setOnline(false);
          setError(
            loadError instanceof Error
              ? `Cannot reach the API: ${loadError.message}`
              : "Cannot reach the API.",
          );
        }
      }
      await refreshAudit();
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshAudit]);

  const selectedAnomaly =
    anomalies.find((anomaly) => anomaly.resource_id === selectedResourceId) ?? null;

  const selectAnomaly = (resourceId: string) => {
    setSelectedResourceId(resourceId);
    setWorkflow(null);
    setSelectedAuditId(null);
    setError(null);
  };

  const runSelectedReview = async () => {
    if (!selectedAnomaly) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = selectedAnomaly.scenario_id
        ? await api.runScenario(selectedAnomaly.scenario_id)
        : await api.submitWorkflow(selectedAnomaly.event);
      setWorkflow(result);
      await refreshAudit();
    } catch (runError) {
      setError(runError instanceof Error ? runError.message : "Workflow failed");
    } finally {
      setBusy(false);
    }
  };

  const runScenario = async (scenarioId: string) => {
    const scenario = scenarios.find((item) => item.scenario_id === scenarioId);
    if (scenario) {
      setSelectedResourceId(scenario.event.resource_id);
    }
    setBusy(true);
    setError(null);
    try {
      const result = await api.runScenario(scenarioId);
      setWorkflow(result);
      await refreshAudit();
    } catch (runError) {
      setError(runError instanceof Error ? runError.message : "Workflow failed");
    } finally {
      setBusy(false);
    }
  };

  const submitCustomEvent = async (event: CostEvent) => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.submitWorkflow(event);
      setWorkflow(result);
      setSelectedResourceId(null);
      await refreshAudit();
    } finally {
      setBusy(false);
    }
  };

  // The ownership and budget panels show the selected anomaly, or the last
  // custom submission when no anomaly is selected.
  const shownEvent = selectedAnomaly?.event ?? workflow?.cost_event ?? null;

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>AA014 · Cloud Cost Anomaly Review</h1>
          <p className="muted small">
            Deterministic FinOps review: intake, variance, ownership, budget and
            change, then a recommendation with evidence and audit.
          </p>
        </div>
        <div className="header-meta">
          <span className={`status-dot ${online ? "online" : "offline"}`} />
          <span className="muted small">
            {online === null ? "checking API" : online ? "API connected" : "API offline"}
          </span>
          {policy ? (
            <span className="muted small">
              · bands MEDIUM ≥ {policy.medium_variance_percent}% / HIGH ≥{" "}
              {policy.high_variance_percent}%
            </span>
          ) : null}
        </div>
      </header>

      {error ? <div className="banner error">{error}</div> : null}

      <main className="layout">
        <AnomalyList
          anomalies={anomalies}
          scenarios={scenarios}
          selectedResourceId={selectedResourceId}
          busy={busy}
          onSelect={selectAnomaly}
          onRunScenario={runScenario}
        />

        <div className="content">
          {selectedAnomaly ? (
            <AnomalyDetail
              anomaly={selectedAnomaly}
              variance={workflow?.variance_metrics ?? null}
              onRunReview={runSelectedReview}
              busy={busy}
            />
          ) : workflow ? (
            <section className="card">
              <h2>Custom submission: {workflow.cost_event.resource_name}</h2>
              <p className="muted small">
                {workflow.cost_event.resource_id} ·{" "}
                {workflow.cost_event.cost_period_start} to{" "}
                {workflow.cost_event.cost_period_end} · current spend{" "}
                {workflow.cost_event.current_cost.toLocaleString("en-US")}{" "}
                {workflow.cost_event.currency}
              </p>
            </section>
          ) : (
            <section className="card">
              <h2>No anomaly selected</h2>
              <p className="muted small">
                Pick an anomaly on the left, or submit a cost event below.
              </p>
            </section>
          )}

          {shownEvent ? (
            <div className="two-column">
              <OwnershipPanel
                event={shownEvent}
                ownership={workflow?.ownership_status ?? null}
                policy={policy}
              />
              <BudgetPanel event={shownEvent} budget={workflow?.budget_flags ?? null} />
            </div>
          ) : null}

          {workflow ? (
            <ReviewResult workflow={workflow} onSelectAudit={setSelectedAuditId} />
          ) : (
            <section className="card hint">
              <h2>Review not started</h2>
              <p className="muted small">
                Press “Run anomaly review” to execute the five agents. The result
                shows every triggered rule, all applicable recommendations, the
                explanation and the audit reference.
              </p>
            </section>
          )}

          <EventForm busy={busy} onSubmit={submitCustomEvent} />

          <AuditTrail
            records={auditRecords}
            selectedAuditId={selectedAuditId}
            onSelect={setSelectedAuditId}
          />
        </div>
      </main>
    </div>
  );
}
