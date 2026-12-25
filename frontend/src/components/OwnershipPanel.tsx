import type { CostEvent, FinOpsPolicy, OwnershipOutput } from "../types";

interface Props {
  event: CostEvent;
  ownership: OwnershipOutput | null;
  policy: FinOpsPolicy | null;
}

export function OwnershipPanel({ event, ownership, policy }: Props) {
  const requiredTags = ownership?.required_tags ?? policy?.required_tags ?? [];
  const missingTags = ownership
    ? ownership.missing_tags
    : requiredTags.filter((tag) => !event.tags[tag]);
  const ownerName = ownership ? ownership.owner : event.owner;

  return (
    <section className="card">
      <h2>Ownership and tagging</h2>
      <p className="muted small">
        {ownership
          ? "Ownership and tag findings for this review."
          : "Recorded ownership and tag details. Run the review to check them."}
      </p>

      <div className="kpi-grid compact">
        <div className="field">
          <span className="field-label">Owner</span>
          <span className={ownerName ? "field-value" : "field-value missing"}>
            {ownerName ?? "Not recorded"}
          </span>
        </div>
        <div className="field">
          <span className="field-label">Required tags</span>
          <span className={missingTags.length === 0 ? "field-value" : "field-value missing"}>
            {missingTags.length === 0
              ? "complete"
              : `${missingTags.length} missing`}
          </span>
        </div>
      </div>

      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Required tag</th>
              <th>Value</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {requiredTags.map((tag) => {
              const value = event.tags[tag];
              return (
                <tr key={tag}>
                  <td>{tag}</td>
                  <td>{value ?? "—"}</td>
                  <td>
                    <span className={value ? "badge tag-ok" : "badge tag-missing"}>
                      {value ? "present" : "missing"}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {ownership && !ownership.is_compliant ? (
        <p className="note warning">
          Cost-allocation gaps: {ownership.missing_metadata.join(", ")}.
        </p>
      ) : null}
    </section>
  );
}
