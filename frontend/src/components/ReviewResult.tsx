import type { WorkflowContext } from "../types";
import {
  ActionChip,
  SeverityBadge,
  formatDateTime,
  formatMoney,
} from "./ui";

interface Props {
  workflow: WorkflowContext;
  onSelectAudit: (auditId: string) => void;
}

export function ReviewResult({ workflow, onSelectAudit }: Props) {
  const decision = workflow.final_recommendation;
  const explanation = workflow.explanation;
  const currency = workflow.cost_event.currency;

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
          </>
        )}
      </section>

      {explanation ? (
        <section className="card">
          <h2>Explanation</h2>
          <p className="headline">{explanation.headline}</p>
          <ul className="narrative">
            {explanation.narrative.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>

          <h3>Supporting evidence</h3>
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

      <section className="card">
        <h2>Agent execution trace</h2>
        <ol className="trace">
          {workflow.agent_outputs.map((trace) => (
            <li key={`${trace.step}-${trace.agent}`} className="trace-item">
              <div className="trace-head">
                <span className="trace-step">{trace.step}</span>
                <strong>{trace.agent}</strong>
                <span className={`badge trace-${trace.status.toLowerCase()}`}>
                  {trace.status}
                </span>
                <span className="muted small">{trace.duration_ms.toFixed(2)} ms</span>
              </div>
              <p className="small">{trace.summary}</p>
            </li>
          ))}
        </ol>
      </section>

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
