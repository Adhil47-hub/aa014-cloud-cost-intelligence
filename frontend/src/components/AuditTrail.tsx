import { useEffect, useState } from "react";

import { api } from "../api";
import type { AuditRecord } from "../types";
import { actionLabel, formatDateTime } from "./ui";

const WORKFLOW_STATUS_LABEL: Record<string, string> = {
  COMPLETED: "Completed",
  INVALID_INPUT: "Input validation failed",
  FAILED: "Failed",
  PENDING: "Pending",
};

const FALLBACK_STATUS_LABEL: Record<string, string> = {
  NONE: "None",
  INPUT_REJECTED: "Input rejected",
  AGENT_FAILURE: "Agent failure",
};

const TRACE_STATUS_LABEL: Record<string, string> = {
  COMPLETED: "Completed",
  SKIPPED: "Skipped",
  FAILED: "Failed",
};

function plainWorkflowStatus(value: string): string {
  return WORKFLOW_STATUS_LABEL[value] ?? (value || "Not recorded");
}

function plainFallbackStatus(value: string): string {
  return FALLBACK_STATUS_LABEL[value] ?? (value || "Not recorded");
}

function plainTraceStatus(value: string): string {
  return TRACE_STATUS_LABEL[value] ?? (value || "Not recorded");
}

function formatAuditDateTime(value: string): string {
  const time = Date.parse(value);
  return Number.isNaN(time) ? value || "Not recorded" : formatDateTime(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function formatJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2) ?? "Not available";
  } catch {
    return "Not available";
  }
}

function statusBadgeClass(status: string): string {
  if (status === "COMPLETED") {
    return "tag-ok";
  }
  if (status === "INVALID_INPUT") {
    return "tag-missing";
  }
  return "severity-medium";
}

interface DetailProps {
  record: AuditRecord;
  onClear: () => void;
}

export function AuditDetail({ record, onClear }: DetailProps) {
  const outputs = Object.entries(record.agent_outputs ?? {});
  const problems = record.errors ?? [];
  const llm = record.llm ?? null;

  return (
    <div className="audit-detail-body">
      <div className="audit-detail-header">
        <div>
          <h3>Audit record detail</h3>
          <p className="muted small">
            Selected record <code className="id-wrap">{record.audit_id}</code>
          </p>
        </div>
        <button type="button" onClick={onClear}>
          Clear selection
        </button>
      </div>

      <dl className="audit-summary">
        <div>
          <dt>Audit ID</dt>
          <dd>
            <code className="id-wrap">{record.audit_id}</code>
          </dd>
        </div>
        <div>
          <dt>Workflow reference</dt>
          <dd>
            <code className="id-wrap">{record.workflow_id || "Not recorded"}</code>
          </dd>
        </div>
        <div>
          <dt>Source</dt>
          <dd>{record.scenario_id ?? "Custom cost snapshot"}</dd>
        </div>
        <div>
          <dt>Executed</dt>
          <dd>{formatAuditDateTime(record.executed_at)}</dd>
        </div>
        <div>
          <dt>Status</dt>
          <dd>{plainWorkflowStatus(record.status)}</dd>
        </div>
        <div>
          <dt>Fallback status</dt>
          <dd>{plainFallbackStatus(record.fallback_status)}</dd>
        </div>
        <div>
          <dt>Input hash</dt>
          <dd>
            <code className="id-wrap">
              {record.input_hash || "Not recorded"}
            </code>
          </dd>
        </div>
      </dl>

      <h4 className="audit-subheading">Recommendation and rules</h4>
      <div className="audit-block">
        <span className="field-label">Final recommendation</span>
        {record.final_actions.length > 0 ? (
          <div className="audit-actions-cell">
            {record.final_actions.map((action) => (
              <span key={action} className="badge neutral">
                {actionLabel(action)}
              </span>
            ))}
          </div>
        ) : (
          <p className="muted small">
            No recommendation was recorded for this audit record.
          </p>
        )}
        {record.explanation_summary ? (
          <p className="small audit-explanation">
            {record.explanation_summary}
          </p>
        ) : (
          <p className="muted small">No explanation summary was recorded.</p>
        )}
        <span className="field-label">Triggered rules</span>
        {record.triggered_rules.length > 0 ? (
          <ul className="audit-rule-list">
            {record.triggered_rules.map((ruleId) => (
              <li key={ruleId}>
                <code className="id-wrap">{ruleId}</code>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">No triggered rules were recorded.</p>
        )}
      </div>

      <h4 className="audit-subheading">Agent sequence</h4>
      {record.agent_sequence.length > 0 ? (
        <ol className="audit-sequence">
          {record.agent_sequence.map((agent, index) => (
            <li key={`${index}-${agent}`}>{agent}</li>
          ))}
        </ol>
      ) : (
        <p className="muted small">No agent sequence was recorded.</p>
      )}

      <h4 className="audit-subheading">Agent outputs</h4>
      {outputs.length > 0 ? (
        outputs.map(([agent, value]) => {
          const entry = isRecord(value) ? value : null;
          const rawStatus =
            entry && typeof entry["status"] === "string"
              ? entry["status"]
              : "UNKNOWN";
          const traceClass =
            rawStatus === "COMPLETED"
              ? "trace-completed"
              : rawStatus === "FAILED"
                ? "trace-failed"
                : "trace-skipped";
          const step =
            entry &&
            typeof entry["step"] === "number" &&
            Number.isFinite(entry["step"])
              ? String(entry["step"])
              : "Not recorded";
          const summary =
            entry && typeof entry["summary"] === "string" && entry["summary"]
              ? entry["summary"]
              : null;
          const duration =
            entry &&
            typeof entry["duration_ms"] === "number" &&
            Number.isFinite(entry["duration_ms"])
              ? `${entry["duration_ms"].toFixed(2)} ms`
              : "Not recorded";
          const output = entry ? entry["output"] : null;

          return (
            <details key={agent} className="audit-output">
              <summary>
                <strong>{agent}</strong>{" "}
                <span className={`badge ${traceClass}`}>
                  {plainTraceStatus(rawStatus)}
                </span>
              </summary>
              <div className="audit-output-body">
                <p className="small">
                  {summary ?? "No summary was recorded for this agent."}
                </p>
                <dl className="audit-mini-list">
                  <div>
                    <dt>Step</dt>
                    <dd>{step}</dd>
                  </div>
                  <div>
                    <dt>Duration</dt>
                    <dd>{duration}</dd>
                  </div>
                </dl>
                {output !== null && output !== undefined ? (
                  <details className="agent-output">
                    <summary>Structured output (JSON)</summary>
                    <pre className="json-output">{formatJson(output)}</pre>
                  </details>
                ) : (
                  <p className="muted small">
                    No structured output was recorded for this agent.
                  </p>
                )}
              </div>
            </details>
          );
        })
      ) : (
        <p className="muted small">No agent outputs were recorded.</p>
      )}

      <h4 className="audit-subheading">Conditional routing</h4>
      {record.route ? (
        <dl className="audit-summary">
          <div>
            <dt>Condition</dt>
            <dd>{record.route.condition}</dd>
          </div>
          <div>
            <dt>Route</dt>
            <dd>{record.route.route}</dd>
          </div>
          <div>
            <dt>Destination</dt>
            <dd>{record.route.destination}</dd>
          </div>
          <div>
            <dt>Reason</dt>
            <dd>{record.route.reason}</dd>
          </div>
        </dl>
      ) : (
        <p className="muted small">
          No conditional routing information was recorded for this workflow.
        </p>
      )}

      <h4 className="audit-subheading">AI explanation metadata</h4>
      {llm ? (
        <dl className="audit-summary">
          <div>
            <dt>Provider</dt>
            <dd>{llm.provider}</dd>
          </div>
          <div>
            <dt>Model</dt>
            <dd>{llm.model}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>{llm.status}</dd>
          </div>
          <div>
            <dt>Fallback used</dt>
            <dd>{llm.fallback_used ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt>Validation status</dt>
            <dd>{llm.validation_status}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>
              {typeof llm.duration_ms === "number" &&
              Number.isFinite(llm.duration_ms)
                ? `${llm.duration_ms.toFixed(2)} ms`
                : "Not recorded"}
            </dd>
          </div>
          <div>
            <dt>Error category</dt>
            <dd>{llm.error_category ?? "None"}</dd>
          </div>
        </dl>
      ) : (
        <p className="muted small">
          No AI explanation metadata was recorded for this audit record.
        </p>
      )}

      {problems.length > 0 ? (
        <>
          <h4 className="audit-subheading">Errors</h4>
          <ul className="narrative limitations">
            {problems.map((message, index) => (
              <li key={`${index}-${message}`}>{message}</li>
            ))}
          </ul>
        </>
      ) : null}

      <details className="audit-output">
        <summary>Policy snapshot (JSON)</summary>
        <pre className="json-output">{formatJson(record.policy)}</pre>
      </details>
      <details className="audit-output">
        <summary>Input reference (JSON)</summary>
        <pre className="json-output">{formatJson(record.input_reference)}</pre>
      </details>
    </div>
  );
}

interface Props {
  records: AuditRecord[];
  loading: boolean;
  error: string | null;
  selectedAuditId: string | null;
  onSelect: (auditId: string | null) => void;
  onRetry: () => void;
}

interface DetailState {
  id: string;
  record: AuditRecord | null;
  error: string | null;
}

export function AuditTrail({
  records,
  loading,
  error,
  selectedAuditId,
  onSelect,
  onRetry,
}: Props) {
  const [detailState, setDetailState] = useState<DetailState | null>(null);

  useEffect(() => {
    if (!selectedAuditId) {
      setDetailState(null);
      return;
    }
    let cancelled = false;
    const requestedId = selectedAuditId;
    api
      .auditRecord(requestedId)
      .then((record) => {
        if (!cancelled) {
          setDetailState({ id: requestedId, record, error: null });
        }
      })
      .catch((detailError: unknown) => {
        if (!cancelled) {
          setDetailState({
            id: requestedId,
            record: null,
            error:
              detailError instanceof Error
                ? detailError.message
                : "The audit record is not available.",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedAuditId]);

  const detailMatches =
    selectedAuditId !== null &&
    detailState !== null &&
    detailState.id === selectedAuditId;

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2>Audit trail</h2>
          <p className="muted small">
            Audit records from this server session, newest first. Each record
            stores the input reference, agent sequence, outputs, rules, and the
            final recommendation.
          </p>
        </div>
        <div className="card-header-actions">
          <button
            type="button"
            onClick={onRetry}
            disabled={loading}
            aria-label="Refresh audit records"
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </div>

      <p className="note neutral-note">
        Audit records are held in memory for this server session and clear when
        the API restarts.
      </p>

      {error ? (
        <div className="note warning" role="alert">
          Cannot load audit records: {error}
        </div>
      ) : null}

      {loading && records.length === 0 ? (
        <p className="muted small" role="status">
          Loading audit records...
        </p>
      ) : null}

      {!loading && !error && records.length === 0 ? (
        <p className="muted small">
          No audit records yet. Run a review to create one.
        </p>
      ) : null}

      {records.length > 0 ? (
        <div className="table-scroll">
          <table className="data-table audit-table">
            <thead>
              <tr>
                <th>Audit record</th>
                <th>Executed</th>
                <th>Recommendation</th>
                <th>Source</th>
                <th>Status</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {records.map((record) => {
                const isSelected = record.audit_id === selectedAuditId;
                return (
                  <tr
                    key={record.audit_id}
                    className={isSelected ? "selected-row" : ""}
                  >
                    <td>
                      <code className="id-wrap">{record.audit_id}</code>
                      <div className="muted small">
                        Workflow{" "}
                        <code className="id-wrap">{record.workflow_id}</code>
                      </div>
                    </td>
                    <td className="small">
                      {formatAuditDateTime(record.executed_at)}
                    </td>
                    <td>
                      {record.final_actions.length > 0 ? (
                        <div className="audit-actions-cell">
                          {record.final_actions.map((action) => (
                            <span key={action} className="badge neutral">
                              {actionLabel(action)}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="muted small">No recommendation</span>
                      )}
                    </td>
                    <td className="small">
                      {record.scenario_id ?? "Custom cost snapshot"}
                    </td>
                    <td>
                      <span
                        className={`badge ${statusBadgeClass(record.status)}`}
                      >
                        {plainWorkflowStatus(record.status)}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        aria-label={
                          isSelected
                            ? `Selected audit record ${record.audit_id}`
                            : `View audit record ${record.audit_id}`
                        }
                        onClick={() => onSelect(record.audit_id)}
                      >
                        {isSelected ? "Selected" : "View"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {selectedAuditId ? (
        detailMatches && detailState.record ? (
          <AuditDetail
            record={detailState.record}
            onClear={() => onSelect(null)}
          />
        ) : (
          <div className="audit-detail-body">
            <div className="audit-detail-header">
              <div>
                <h3>Audit record detail</h3>
                <p className="muted small">
                  Selected record{" "}
                  <code className="id-wrap">{selectedAuditId}</code>
                </p>
              </div>
              <button type="button" onClick={() => onSelect(null)}>
                Clear selection
              </button>
            </div>
            {detailMatches && detailState.error ? (
              <div className="note warning" role="alert">
                Cannot load audit record {selectedAuditId}:{" "}
                {detailState.error}
              </div>
            ) : (
              <p className="muted small" role="status">
                Loading audit record {selectedAuditId}...
              </p>
            )}
          </div>
        )
      ) : (
        <p className="muted small audit-detail-hint">
          Select an audit record to see its full detail.
        </p>
      )}
    </section>
  );
}
