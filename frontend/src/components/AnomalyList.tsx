import type { AnomalyRecord, ScenarioSummary } from "../types";
import { formatMoney, formatSignedPercent } from "./ui";

interface Props {
  anomalies: AnomalyRecord[];
  scenarios: ScenarioSummary[];
  selectedResourceId: string | null;
  busy: boolean;
  onSelect: (resourceId: string) => void;
  onRunScenario: (scenarioId: string) => void;
}

export function AnomalyList({
  anomalies,
  scenarios,
  selectedResourceId,
  busy,
  onSelect,
  onRunScenario,
}: Props) {
  return (
    <aside className="sidebar">
      <section className="card">
        <h2>Cost snapshots</h2>
        <p className="muted small">
          Seeded cost snapshots for review. Select one to see its details.
        </p>
        {anomalies.length === 0 ? (
          <p className="muted small">No cost snapshots are available.</p>
        ) : (
          <ul className="anomaly-list">
            {anomalies.map((anomaly) => {
              const event = anomaly.event;
              const variance =
                event.baseline_cost > 0
                  ? ((event.current_cost - event.baseline_cost) /
                      event.baseline_cost) *
                    100
                  : null;
              const direction = variance !== null && variance >= 0 ? "up" : "down";
              const selected = selectedResourceId === anomaly.resource_id;
              return (
                <li key={anomaly.resource_id}>
                  <button
                    type="button"
                    className={`anomaly-item ${selected ? "selected" : ""}`}
                    aria-pressed={selected}
                    onClick={() => onSelect(anomaly.resource_id)}
                  >
                    <span className="anomaly-name">{anomaly.resource_name}</span>
                    <span className="muted small">
                      {anomaly.resource_type} · {anomaly.resource_id}
                    </span>
                    <span className="anomaly-numbers">
                      <span>
                        <span className="anomaly-number-label">Current</span>{" "}
                        {formatMoney(event.current_cost, event.currency)}
                      </span>
                      {variance !== null ? (
                        <span className={`variance ${direction}`}>
                          {formatSignedPercent(variance)}
                        </span>
                      ) : (
                        <span className="muted">Variance unavailable</span>
                      )}
                    </span>
                    <span className="anomaly-numbers">
                      <span>
                        <span className="anomaly-number-label">Baseline</span>{" "}
                        {formatMoney(event.baseline_cost, event.currency)}
                      </span>
                    </span>
                    <span className="anomaly-owner muted small">
                      Owner: {event.owner ?? "Not recorded"}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="card">
        <h2>Sample scenarios</h2>
        <p className="muted small">
          Run a complete review with seeded input.
        </p>
        <ul className="scenario-list">
          {scenarios.map((scenario) => (
            <li key={scenario.scenario_id}>
              <button
                type="button"
                className="scenario-button"
                disabled={busy}
                onClick={() => onRunScenario(scenario.scenario_id)}
                title={scenario.description}
              >
                {scenario.name}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </aside>
  );
}
