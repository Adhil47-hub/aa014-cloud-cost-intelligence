import type { MonthlySpend } from "../types";
import { formatMoney } from "./ui";

interface Props {
  history: MonthlySpend[];
  currentLabel: string;
  currentCost: number;
  baselineCost: number;
  currency: string;
}

export function CostTrend({
  history,
  currentLabel,
  currentCost,
  baselineCost,
  currency,
}: Props) {
  const points = [
    ...history.map((item) => ({ label: item.month, cost: item.cost, current: false })),
    { label: currentLabel, cost: currentCost, current: true },
  ];
  const max = Math.max(...points.map((point) => point.cost), baselineCost, 1);

  return (
    <div className="trend">
      <div className="trend-baseline" style={{ bottom: `${(baselineCost / max) * 100}%` }}>
        <span>baseline {formatMoney(baselineCost, currency)}</span>
      </div>
      <div className="trend-bars">
        {points.map((point) => (
          <div className="trend-column" key={`${point.label}-${point.current}`}>
            <div className="trend-value">
              {formatMoney(point.cost, currency)}
            </div>
            <div
              className={`trend-bar ${point.current ? "current" : ""}`}
              style={{ height: `${Math.max((point.cost / max) * 100, 2)}%` }}
              title={`${point.label}: ${formatMoney(point.cost, currency)}`}
            />
            <div className="trend-label">
              {point.label}
              {point.current ? " (current)" : ""}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
