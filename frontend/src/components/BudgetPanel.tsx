import type { BudgetChangeOutput, CostEvent } from "../types";
import { formatMoney, formatSignedPercent } from "./ui";

interface Props {
  event: CostEvent;
  budget: BudgetChangeOutput | null;
}

export function BudgetPanel({ event, budget }: Props) {
  const threshold = budget?.budget_threshold ?? event.budget_threshold;
  const current = budget?.current_cost ?? event.current_cost;
  const utilisation = budget?.budget_utilisation_percent ?? (current / threshold) * 100;
  const breached = budget?.budget_breached ?? current > threshold;
  const excess = budget?.budget_excess ?? Math.max(current - threshold, 0);
  const plannedChange = budget?.planned_change ?? event.planned_change;

  return (
    <section className="card">
      <h2>Budget and planned change</h2>
      <p className="muted small">
        {budget
          ? "Budget and change findings for this review."
          : "Recorded budget and change details. Run the review to check them."}
      </p>

      <div className="progress">
        <div
          className={`progress-fill ${breached ? "over" : ""}`}
          style={{ width: `${Math.min(utilisation, 100)}%` }}
        />
      </div>
      <div className="progress-caption">
        <span>
          {formatMoney(current, event.currency)} of{" "}
          {formatMoney(threshold, event.currency)} ({utilisation.toFixed(2)}%)
        </span>
        <span className={breached ? "variance up" : "muted"}>
          {breached
            ? `over budget by ${formatMoney(excess, event.currency)}`
            : "within budget"}
        </span>
      </div>

      <dl className="definition-list">
        <div>
          <dt>Planned change</dt>
          <dd>
            <span className={plannedChange ? "badge tag-ok" : "badge neutral"}>
              {plannedChange ? "approved change recorded" : "none recorded"}
            </span>
          </dd>
        </div>
        <div>
          <dt>Change reference</dt>
          <dd>{budget?.change_reference ?? event.change_reference ?? "—"}</dd>
        </div>
        <div>
          <dt>Change note</dt>
          <dd>{budget?.change_note ?? event.change_note ?? "—"}</dd>
        </div>
        <div>
          <dt>Variance versus baseline</dt>
          <dd>
            {formatSignedPercent(
              ((current - event.baseline_cost) / event.baseline_cost) * 100,
            )}
          </dd>
        </div>
      </dl>
    </section>
  );
}
