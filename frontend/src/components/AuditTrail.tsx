import type { AuditRecord } from "../types";
import { formatDateTime } from "./ui";

interface Props {
  records: AuditRecord[];
  selectedAuditId: string | null;
  onSelect: (auditId: string) => void;
}

export function AuditTrail({ records, selectedAuditId, onSelect }: Props) {
  return (
    <section className="card">
      <h2>Audit trail</h2>
      <p className="muted small">
        In-memory audit records, newest first. Each run stores the input, agent
        sequence, outputs, rules and the final recommendation.
      </p>
      {records.length === 0 ? (
        <p className="muted small">No audit records yet. Run a review.</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th>Audit ID</th>
                <th>Executed</th>
                <th>Actions</th>
                <th>Rules</th>
                <th>LLM</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {records.map((record) => (
                <tr
                  key={record.audit_id}
                  className={record.audit_id === selectedAuditId ? "highlight-row" : ""}
                  onClick={() => onSelect(record.audit_id)}
                >
                  <td>
                    <code>{record.audit_id}</code>
                    <div className="muted small">{record.scenario_id ?? "custom input"}</div>
                  </td>
                  <td>{formatDateTime(record.executed_at)}</td>
                  <td>{record.final_actions.join(", ") || "none"}</td>
                  <td className="small">{record.triggered_rules.join(", ") || "none"}</td>
                  <td className="small">{record.llm ? record.llm.status : "—"}</td>
                  <td>
                    <span
                      className={
                        record.fallback_status === "NONE"
                          ? "badge tag-ok"
                          : "badge tag-missing"
                      }
                    >
                      {record.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
