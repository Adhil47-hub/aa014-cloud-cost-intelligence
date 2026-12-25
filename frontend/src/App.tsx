import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";
import { AnomalyDetail } from "./components/AnomalyDetail";
import { AnomalyList } from "./components/AnomalyList";
import { AuditTrail } from "./components/AuditTrail";
import { BudgetPanel } from "./components/BudgetPanel";
import { EventForm } from "./components/EventForm";
import { OwnershipPanel } from "./components/OwnershipPanel";
import { RecentReviews } from "./components/RecentReviews";
import { ReviewResult } from "./components/ReviewResult";
import { WorkflowConsole } from "./components/WorkflowConsole";
import type {
  AnomalyRecord,
  AuditRecord,
  CostEvent,
  FinOpsPolicy,
  ScenarioSummary,
  WorkflowContext,
  WorkflowSummary,
} from "./types";

type ViewId = "overview" | "new-review" | "results" | "recent" | "advanced";

const NAV_ITEMS: { id: ViewId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "new-review", label: "New Cost Review" },
  { id: "results", label: "Review Results" },
  { id: "recent", label: "Recent Reviews" },
  { id: "advanced", label: "Advanced Explainability & Audit" },
];

export default function App() {
  const [view, setView] = useState<ViewId>("overview");
  const [anomalies, setAnomalies] = useState<AnomalyRecord[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [policy, setPolicy] = useState<FinOpsPolicy | null>(null);
  const [auditRecords, setAuditRecords] = useState<AuditRecord[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [workflowSummaries, setWorkflowSummaries] = useState<WorkflowSummary[]>(
    [],
  );
  const [recentLoading, setRecentLoading] = useState(false);
  const [recentError, setRecentError] = useState<string | null>(null);
  const [openingWorkflowId, setOpeningWorkflowId] = useState<string | null>(
    null,
  );
  const [selectedResourceId, setSelectedResourceId] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowContext | null>(null);
  const [selectedAuditId, setSelectedAuditId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);
  const mainRef = useRef<HTMLElement | null>(null);
  const firstRender = useRef(true);

  const refreshAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      setAuditRecords(await api.auditRecords());
      setAuditError(null);
    } catch (auditLoadError) {
      setAuditError(
        auditLoadError instanceof Error
          ? auditLoadError.message
          : "Cannot load audit records.",
      );
    } finally {
      setAuditLoading(false);
    }
  }, []);

  const refreshWorkflows = useCallback(async () => {
    setRecentLoading(true);
    try {
      setWorkflowSummaries(await api.workflows());
      setRecentError(null);
    } catch (recentLoadError) {
      setRecentError(
        recentLoadError instanceof Error
          ? recentLoadError.message
          : "Cannot load recent reviews.",
      );
    } finally {
      setRecentLoading(false);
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
      await Promise.all([refreshAudit(), refreshWorkflows()]);
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshAudit, refreshWorkflows]);

  useEffect(() => {
    if (view === "recent") {
      void refreshWorkflows();
    }
  }, [view, refreshWorkflows]);

  // Move focus to the page when the view changes so keyboard and screen
  // reader users start at the new content.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    mainRef.current?.focus();
  }, [view]);

  useEffect(() => {
    if (view === "advanced") {
      void refreshAudit();
    }
  }, [view, refreshAudit]);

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
      await Promise.all([refreshAudit(), refreshWorkflows()]);
      setView("results");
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
      await Promise.all([refreshAudit(), refreshWorkflows()]);
      setView("results");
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
      await Promise.all([refreshAudit(), refreshWorkflows()]);
      setView("results");
    } finally {
      setBusy(false);
    }
  };

  const openAudit = (auditId: string) => {
    setSelectedAuditId(auditId);
    setView("advanced");
  };

  const openWorkflow = async (workflowId: string) => {
    setOpeningWorkflowId(workflowId);
    setRecentError(null);
    setError(null);
    try {
      const result = await api.workflow(workflowId);
      const matchingAnomaly = result.scenario_id
        ? anomalies.find(
            (anomaly) => anomaly.scenario_id === result.scenario_id,
          )
        : undefined;
      setSelectedResourceId(matchingAnomaly?.resource_id ?? null);
      setWorkflow(result);
      setSelectedAuditId(null);
      setView("results");
    } catch (openError) {
      setRecentError(
        openError instanceof Error
          ? openError.message
          : "Cannot load the selected review.",
      );
    } finally {
      setOpeningWorkflowId(null);
    }
  };

  // The ownership and budget panels show the selected anomaly, or the last
  // custom submission when no anomaly is selected.
  const shownEvent = selectedAnomaly?.event ?? workflow?.cost_event ?? null;

  const apiStatusClass =
    online === true ? "online" : online === false ? "offline" : "";

  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            AA014
          </span>
          <div className="brand-text">
            <span className="brand-product">Cloud Cost Anomaly Review</span>
            <span className="brand-id">Cloud FinOps review and audit</span>
          </div>
        </div>
        <div className="api-status" role="status">
          <span className={`status-dot ${apiStatusClass}`} />
          <span>
            {online === null
              ? "Checking API"
              : online
                ? "API connected"
                : "API offline"}
          </span>
        </div>
      </header>

      <nav className="app-nav" aria-label="Main sections">
        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`nav-item ${view === item.id ? "active" : ""}`}
            aria-current={view === item.id ? "page" : undefined}
            onClick={() => setView(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {error ? (
        <div className="banner error" role="alert">
          {error}
        </div>
      ) : null}

      <main className="page" ref={mainRef} tabIndex={-1}>
        {view === "overview" ? (
          <>
            <section className="card overview-hero">
              <p className="eyebrow">Cloud FinOps review</p>
              <h1>AA014 — Cloud Cost Anomaly Review Intelligence</h1>
              <p className="overview-purpose">
                Review cloud cost snapshots with consistent, deterministic rules.
                Get every applicable recommendation, the evidence behind it, and
                an audit record.
              </p>
              <p className="overview-problem">
                A cost change can be expected growth, a missing owner or tag, a
                budget breach, or an unexplained spike. AA014 applies the same
                configured rules to each snapshot so FinOps analysts, cloud
                operations leads, and application owners can tell expected
                changes from anomalies that need a clear next step.
              </p>
              <div className="hero-actions">
                <button
                  type="button"
                  className="primary"
                  onClick={() => setView("new-review")}
                >
                  Start a Cost Review
                </button>
                <button type="button" onClick={() => setView("recent")}>
                  View Recent Reviews
                </button>
              </div>
            </section>

            <div className="overview-grid">
              <section className="card">
                <h2>How a review works</h2>
                <ol className="process-list">
                  <li>Choose a seeded cost snapshot or submit a cost snapshot.</li>
                  <li>
                    Validate the input and calculate the change from baseline.
                  </li>
                  <li>
                    Check ownership, required tags, budget threshold, and planned
                    change.
                  </li>
                  <li>
                    Evaluate every deterministic rule and keep all applicable
                    recommendations.
                  </li>
                  <li>
                    Return the explanation, supporting evidence, and audit
                    record.
                  </li>
                </ol>
                <p className="muted small overview-note">
                  The workflow recommends a review path only. It never shuts
                  down, resizes, or changes a cloud resource.
                </p>
              </section>

              <section className="card">
                <h2>Active review policy</h2>
                {policy ? (
                  <dl className="policy-list">
                    <div>
                      <dt>Variance bands</dt>
                      <dd>
                        Medium from {policy.medium_variance_percent}% · High from{" "}
                        {policy.high_variance_percent}%
                      </dd>
                    </div>
                    <div>
                      <dt>Required cost-allocation tags</dt>
                      <dd>{policy.required_tags.join(", ")}</dd>
                    </div>
                    <div>
                      <dt>Longest review period</dt>
                      <dd>{policy.max_period_days} days</dd>
                    </div>
                    <div>
                      <dt>Automated resource shutdown</dt>
                      <dd>
                        {policy.allow_automated_resource_shutdown
                          ? "Allowed by policy"
                          : "Not allowed"}
                      </dd>
                    </div>
                  </dl>
                ) : (
                  <p className="muted small">
                    {online === null
                      ? "Loading policy information..."
                      : "Policy information is not available."}
                  </p>
                )}
                <p className="muted small overview-note">
                  Values come from the active backend policy.
                </p>
              </section>
            </div>
          </>
        ) : null}

        {view === "new-review" ? (
          <>
            <header className="page-heading">
              <h1>New Cost Review</h1>
              <p className="muted">
                Choose a seeded cost snapshot, run a sample scenario, or submit
                a cost snapshot below.
              </p>
            </header>

            <div className="layout">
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
                    <BudgetPanel
                      event={shownEvent}
                      budget={workflow?.budget_flags ?? null}
                    />
                  </div>
                ) : null}

                <EventForm
                  busy={busy}
                  policy={policy}
                  onSubmit={submitCustomEvent}
                />
              </div>
            </div>
          </>
        ) : null}

        {view === "results" ? (
          <>
            <header className="page-heading">
              <h1>Review Results</h1>
              <p className="muted">
                The recommendation, supporting evidence, and explanation for the
                current review.
              </p>
            </header>

            {workflow ? (
              <ReviewResult
                workflow={workflow}
                policy={policy}
                onSelectAudit={openAudit}
              />
            ) : (
              <section className="card empty-state">
                <h2>No review result yet</h2>
                <p className="muted">
                  Run a seeded sample scenario or submit a cost snapshot to see
                  the recommendation and evidence here.
                </p>
                <div className="hero-actions">
                  <button
                    type="button"
                    className="primary"
                    onClick={() => setView("new-review")}
                  >
                    Start a Cost Review
                  </button>
                </div>
              </section>
            )}
          </>
        ) : null}

        {view === "recent" ? (
          <>
            <header className="page-heading">
              <h1>Recent Reviews</h1>
              <p className="muted">
                Open a previous review to see its full result and evidence.
              </p>
            </header>

            <RecentReviews
              summaries={workflowSummaries}
              loading={recentLoading}
              error={recentError}
              openingId={openingWorkflowId}
              selectedWorkflowId={workflow?.workflow_id ?? null}
              onOpen={openWorkflow}
              onRefresh={refreshWorkflows}
              onStartReview={() => setView("new-review")}
            />
          </>
        ) : null}

        {view === "advanced" ? (
          <>
            <header className="page-heading">
              <h1>Advanced Explainability &amp; Audit</h1>
              <p className="muted">
                Workflow trace, agent outputs, rule detail, AI metadata, and
                audit records for the selected review.
              </p>
            </header>

            <WorkflowConsole workflow={workflow} policy={policy} />
            <AuditTrail
              records={auditRecords}
              loading={auditLoading}
              error={auditError}
              selectedAuditId={selectedAuditId}
              onSelect={setSelectedAuditId}
              onRetry={refreshAudit}
            />
          </>
        ) : null}
      </main>
    </div>
  );
}
