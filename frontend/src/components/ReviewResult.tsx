import type {
  LLMEnhancement,
  LLMExplanationContent,
  Severity,
  WorkflowContext,
} from "../types";
import {
  ActionChip,
  SeverityBadge,
  formatDateTime,
  formatMoney,
} from "./ui";

function validLlmContent(
  llm: LLMEnhancement | null | undefined,
): LLMExplanationContent | null {
  if (!llm || llm.status !== "SUCCESS" || !llm.content) {
    return null;
  }
  const { summary, reasons, investigation_summary } = llm.content;
  if (typeof summary !== "string" || summary.trim().length === 0) {
    return null;
  }
  if (
    typeof investigation_summary !== "string" ||
    investigation_summary.trim().length === 0
  ) {
    return null;
  }
  if (!Array.isArray(reasons) || reasons.length === 0) {
    return null;
  }
  if (
    !reasons.every(
      (reason) => typeof reason === "string" && reason.trim().length > 0,
    )
  ) {
    return null;
  }
  return llm.content;
}

function llmPresentation(llm: LLMEnhancement | null | undefined): {
  label: string;
  className: string;
  note: string;
} {
  if (!llm) {
    return {
      label: "Deterministic explanation",
      className: "neutral",
      note: "No LLM enhancement metadata is recorded for this run.",
    };
  }
  if (llm.status === "SUCCESS") {
    if (!validLlmContent(llm)) {
      return {
        label: "Deterministic explanation",
        className: "neutral",
        note: "The LLM status is SUCCESS but valid enhanced content is missing. The deterministic explanation is shown.",
      };
    }
    return {
      label: "LLM-enhanced",
      className: "tag-ok",
      note: "The LLM rewrote the deterministic findings in clear language. It did not change the recommendation, rules, route, priority, score, evidence or actions.",
    };
  }
  if (llm.status === "DISABLED") {
    return {
      label: "LLM disabled",
      className: "neutral",
      note: "The controlled LLM enhancement is disabled. The deterministic explanation is shown.",
    };
  }
  if (llm.status === "SKIPPED") {
    return {
      label: "LLM skipped",
      className: "neutral",
      note: "The LLM enhancement was skipped for this workflow. The deterministic explanation is shown.",
    };
  }
  const category = llm.error_category ? ` (${llm.error_category})` : "";
  return {
    label: "Deterministic fallback",
    className: "tag-missing",
    note: `LLM enhancement was not used: ${llm.status}${category}. The deterministic explanation is shown.`,
  };
}

interface Props {
  workflow: WorkflowContext;
  onSelectAudit: (auditId: string) => void;
  children?: React.ReactNode;
}

// Base score by variance severity (backend PRIORITY_SCORE_BASE), plus 10 per extra action.
const SCORE_BASE: Record<Severity, number> = { LOW: 15, MEDIUM: 45, HIGH: 75 };

export function ReviewResult({ workflow, onSelectAudit, children }: Props) {
  const decision = workflow.final_recommendation;
  const explanation = workflow.explanation;
  const currency = workflow.cost_event.currency;
  const llm = explanation?.llm ?? null;
  const llmView = llmPresentation(llm);
  const llmContent = validLlmContent(llm);

  return (
    <>
      <section className="card decision">
        <div className="card-header">
          <div>
            <h2>FinOps recommendation</h2>
            <p className="muted small">
              Workflow {workflow.workflow_id}
              {workflow.scenario_id ? ` · ${workflow.scenario_id}` : ""} ·{" "}
              {workflow.status}
            </p>
          </div>
          {decision ? (
            <div className="decision-meta">
              <span className="muted small">Review priority</span>
              <SeverityBadge severity={decision.priority} />
              <span className="muted small">Score {decision.score}</span>
            </div>
          ) : null}
        </div>

        {decision &&
        decision.decision_status === "RECOMMENDED" &&
        workflow.variance_metrics ? (
          <p className="muted small score-hint">
            Priority is HIGH when BUDGET_ESCALATION or INVESTIGATE_SPIKE is
            present, MEDIUM when TAGGING_FIX or OWNER_REVIEW is present, and LOW
            otherwise. Score {decision.score} = base{" "}
            {SCORE_BASE[workflow.variance_metrics.severity]} for{" "}
            {workflow.variance_metrics.severity} variance size + 10 per extra
            action beyond the first, capped at 100.
          </p>
        ) : null}

        {decision === null ? (
          <p className="note warning">No decision output was produced.</p>
        ) : (
          <>
            <div className="action-row">
              {decision.actions.length === 0 ? (
                <span className="note warning">
                  No recommendation ({decision.decision_status}).
                </span>
              ) : (
                decision.actions.map((action) => (
                  <ActionChip key={action} action={action} />
                ))
              )}
            </div>
            {!decision.is_actionable ? (
              <p className="note warning">
                The decision engine did not produce an actionable recommendation.
                See the errors and validation result below.
              </p>
            ) : null}

            <h3>Triggered rules</h3>
            <ul className="rule-list">
              {decision.rule_evaluations
                .filter((rule) => rule.triggered)
                .map((rule) => (
                  <li key={rule.rule_id} className="rule triggered">
                    <div className="rule-head">
                      <code>{rule.rule_id}</code>
                      <ActionChip action={rule.action} />
                    </div>
                    <p className="small muted">{rule.description}</p>
                    <p>{rule.reason}</p>
                  </li>
                ))}
              {decision.rule_evaluations.filter((rule) => rule.triggered).length ===
              0 ? (
                <li className="muted small">No rule was triggered.</li>
              ) : null}
            </ul>

            <h3>All evaluated rules (no rule suppresses another)</h3>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Rule</th>
                    <th>Action</th>
                    <th>Result</th>
                  </tr>
                </thead>
                <tbody>
                  {decision.rule_evaluations.map((rule) => (
                    <tr key={rule.rule_id}>
                      <td>
                        <code>{rule.rule_id}</code>
                        <div className="muted small">{rule.description}</div>
                      </td>
                      <td>{rule.action}</td>
                      <td>
                        <span className={rule.triggered ? "badge tag-missing" : "badge neutral"}>
                          {rule.triggered ? "triggered" : "not triggered"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {explanation ? (
        <section className="card">
          <h2>Explanation</h2>
          <p className="muted small">
            Explanation source:{" "}
            <span className={`badge ${llmView.className}`}>{llmView.label}</span>
            {llm ? (
              <>
                {" "}
                <span>
                  {llm.provider} · {llm.model}
                  {llm.duration_ms >= 0 ? ` · ${llm.duration_ms.toFixed(2)} ms` : ""}
                </span>
              </>
            ) : null}
          </p>
          <p className="muted small">{llmView.note}</p>

          {llmContent ? (
            <div className="llm-enhancement">
              <h3>LLM-enhanced summary</h3>
              <p className="headline">{llmContent.summary}</p>
              <h3>LLM-enhanced reasons</h3>
              <ul className="narrative">
                {llmContent.reasons.map((line, index) => (
                  <li key={`${index}-${line}`}>{line}</li>
                ))}
              </ul>
              <h3>LLM investigation summary</h3>
              <p>{llmContent.investigation_summary}</p>
              <p className="muted small">
                Enhanced text only. The deterministic recommendation, rules,
                route, priority, score and evidence are unchanged.
              </p>
            </div>
          ) : null}

          <h3>Deterministic explanation</h3>
          <p className="headline">{explanation.headline}</p>
          <ul className="narrative">
            {explanation.narrative.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>

          <h3>Supporting evidence</h3>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Metric</th>
                  <th>Value</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {explanation.evidence.map((item) => (
                  <tr key={`${item.source_agent}-${item.metric}`}>
                    <td>{item.source_agent}</td>
                    <td>{item.metric}</td>
                    <td>
                      <strong>{item.value}</strong>
                    </td>
                    <td className="muted small">{item.detail}</td>
                  </tr>
                ))}
                {explanation.evidence.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="muted small">
                      No evidence was produced for this workflow.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          {explanation.limitations.length > 0 ? (
            <>
              <h3>Limitations and missing data</h3>
              <ul className="narrative limitations">
                {explanation.limitations.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </>
          ) : null}

          <h3>Guardrails</h3>
          <ul className="narrative guardrails">
            {explanation.guardrails.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {children}

      <section className="card">
        <h2>Audit</h2>
        {workflow.audit_reference ? (
          <button
            type="button"
            className="link-button"
            onClick={() => onSelectAudit(workflow.audit_reference as string)}
          >
            Open audit record {workflow.audit_reference}
          </button>
        ) : (
          <p className="muted small">No audit reference.</p>
        )}
        <dl className="definition-list">
          <div>
            <dt>Workflow ID</dt>
            <dd>
              <code>{workflow.workflow_id}</code>
            </dd>
          </div>
          <div>
            <dt>Submitted</dt>
            <dd>{formatDateTime(workflow.submitted_at)}</dd>
          </div>
          <div>
            <dt>Completed</dt>
            <dd>
              {workflow.completed_at ? formatDateTime(workflow.completed_at) : "—"}
            </dd>
          </div>
          <div>
            <dt>Agents executed</dt>
            <dd>{workflow.agent_outputs.map((trace) => trace.agent).join(" → ")}</dd>
          </div>
          <div>
            <dt>Audit reference</dt>
            <dd className="small">
              <code>{workflow.audit_reference ?? "not recorded"}</code>
            </dd>
          </div>
          <div>
            <dt>Errors</dt>
            <dd>
              {workflow.errors.length === 0
                ? "none"
                : workflow.errors.join(" | ")}
            </dd>
          </div>
        </dl>
        <p className="muted small">
          Reviewed spend: {formatMoney(workflow.cost_event.current_cost, currency)}.
          Audit records are stored in memory for this MVP.
        </p>
      </section>
    </>
  );
}
