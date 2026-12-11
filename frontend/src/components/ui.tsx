import type { ActionType, Severity } from "../types";

export const ACTION_LABELS: Record<ActionType, string> = {
  TAGGING_FIX: "Tagging fix",
  BUDGET_ESCALATION: "Budget escalation",
  INVESTIGATE_SPIKE: "Investigate spike",
  OWNER_REVIEW: "Owner review",
  NO_ACTION: "No action",
};

export function formatMoney(value: number, currency = "USD"): string {
  return `${value.toLocaleString("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })} ${currency}`;
}

export function formatSignedPercent(value: number): string {
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "medium",
  });
}

export function actionClass(action: ActionType): string {
  return `chip action-${action.toLowerCase().replace(/_/g, "-")}`;
}

export function ActionChip({ action }: { action: ActionType }) {
  return <span className={actionClass(action)}>{ACTION_LABELS[action]}</span>;
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span className={`badge severity-${severity.toLowerCase()}`}>{severity}</span>
  );
}

export function Field({
  label,
  value,
  hint,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
}) {
  return (
    <div className="field">
      <span className="field-label">{label}</span>
      <span className="field-value">{value}</span>
      {hint ? <span className="field-hint">{hint}</span> : null}
    </div>
  );
}
