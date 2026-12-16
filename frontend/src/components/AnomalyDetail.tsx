import type { AnomalyRecord, VarianceOutput } from "../types";
import { CostTrend } from "./CostTrend";
import { Field, SeverityBadge, formatMoney, formatSignedPercent } from "./ui";

interface Props {
  anomaly: AnomalyRecord;
  variance: VarianceOutput | null;
  onRunReview: () => void;
  busy: boolean;
}

export function AnomalyDetail({ anomaly, variance, onRunReview, busy }: Props) {
  const event = anomaly.event;
  const absolute = event.current_cost - event.baseline_cost;
  const percentage = (absolute / event.baseline_cost) * 100;
  const budgetUtilisation =
    (event.current_cost / event.budget_threshold) * 100;

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2>{event.resource_name}</h2>
          <p className="muted small">
            {event.resource_type} · {event.resource_id} · subscription{" "}
            {event.subscription_id ?? "not recorded"}
          </p>
        </div>
        <div className="card-header-actions">
          <span className="muted small">
            {event.cost_period_start} to {event.cost_period_end}
          </span>
          <button type="button" className="primary" onClick={onRunReview} disabled={busy}>
            {busy ? "Running workflow..." : "Run anomaly review"}
          </button>
        </div>
      </div>

      <p className="description">{anomaly.description}</p>

      <div className="kpi-grid">
        <Field label="Baseline spend" value={formatMoney(event.baseline_cost, event.currency)} />
        <Field label="Current spend" value={formatMoney(event.current_cost, event.currency)} />
        <Field
          label="Variance"
          value={
            <span className={absolute >= 0 ? "variance up" : "variance down"}>
              {formatSignedPercent(percentage)}
            </span>
          }
          hint={formatMoney(absolute, event.currency)}
        />
        <Field
          label="Variance severity"
          value={variance ? <SeverityBadge severity={variance.severity} /> : "not calculated"}
          hint={
            variance
              ? `bands: MEDIUM >= ${variance.thresholds.medium_variance_percent}%, HIGH >= ${variance.thresholds.high_variance_percent}%`
              : "run the review to calculate"
          }
        />
        <Field
          label="Budget"
          value={formatMoney(event.budget_threshold, event.currency)}
          hint={`${budgetUtilisation.toFixed(2)}% utilisation`}
        />
      </div>

      <h3>Current and historical spending</h3>
      <CostTrend
        history={anomaly.history}
        currentLabel={event.cost_period_start.slice(0, 7)}
        currentCost={event.current_cost}
        baselineCost={event.baseline_cost}
        currency={event.currency}
      />

      <h3>Variance table</h3>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Month</th>
              <th>Spend</th>
              <th>Change from previous month</th>
            </tr>
          </thead>
          <tbody>
            {anomaly.history.map((month, index) => {
              const previous = anomaly.history[index - 1];
              const change = previous
                ? ((month.cost - previous.cost) / previous.cost) * 100
                : null;
              return (
                <tr key={month.month}>
                  <td>{month.month}</td>
                  <td>{formatMoney(month.cost, event.currency)}</td>
                  <td>{change === null ? "—" : formatSignedPercent(change)}</td>
                </tr>
              );
            })}
            <tr className="highlight-row">
              <td>{event.cost_period_start.slice(0, 7)} (current)</td>
              <td>{formatMoney(event.current_cost, event.currency)}</td>
              <td>
                <span className={absolute >= 0 ? "variance up" : "variance down"}>
                  {formatSignedPercent(percentage)} vs baseline
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
