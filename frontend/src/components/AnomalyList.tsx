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
        <h2>Cost anomalies</h2>
        <p className="muted small">Seeded cost snapshots for the review period.</p>
        <ul className="anomaly-list">
          {anomalies.map((anomaly) => {
            const event = anomaly.event;
            const variance =
              ((event.current_cost - event.baseline_cost) / event.baseline_cost) *
              100;
            const direction = variance >= 0 ? "up" : "down";
            return (
              <li key={anomaly.resource_id}>
                <button
                  type="button"
                  className={`anomaly-item ${
                    selectedResourceId === anomaly.resource_id ? "selected" : ""
                  }`}
                  onClick={() => onSelect(anomaly.resource_id)}
                >
                  <span className="anomaly-name">{anomaly.resource_name}</span>
                  <span className="muted small">
                    {anomaly.resource_type} · {anomaly.resource_id}
                  </span>
                  <span className="anomaly-numbers">
                    <span>{formatMoney(event.current_cost, event.currency)}</span>
                    <span className={`variance ${direction}`}>
                      {formatSignedPercent(variance)}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="card">
        <h2>Sample scenarios</h2>
        <p className="muted small">
          Each scenario runs the full workflow with seeded input.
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
