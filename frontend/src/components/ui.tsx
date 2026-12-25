import type { ActionType, Severity } from "../types";

export const ACTION_LABELS: Record<ActionType, string> = {
  TAGGING_FIX: "Tagging fix",
  BUDGET_ESCALATION: "Budget escalation",
  INVESTIGATE_SPIKE: "Investigate spike",
  OWNER_REVIEW: "Owner review",
  NO_ACTION: "No action",
};

export interface ActionGuidance {
  title: string;
  description: string;
  nextStep: string;
}

// Business meaning and next step for each recommendation. The definitions
// follow the Product Bible (sections 6, 12 and 13) and do not change any
// backend decision.
export const ACTION_GUIDANCE: Record<ActionType, ActionGuidance> = {
  TAGGING_FIX: {
    title: "Fix ownership and allocation tags",
    description:
      "The resource is missing an owner or one or more required cost-allocation tags.",
    nextStep:
      "Assign an owner and add the missing allocation tags, then review again.",
  },
  BUDGET_ESCALATION: {
    title: "Escalate the budget breach",
    description: "Current spend is above the configured budget threshold.",
    nextStep: "Escalate the budget breach to the appropriate budget owner.",
  },
  INVESTIGATE_SPIKE: {
    title: "Investigate the unexplained cost increase",
    description:
      "Spend increased by a large amount and no approved planned change is recorded.",
    nextStep:
      "Investigate the unexplained cost increase with the resource owner.",
  },
  OWNER_REVIEW: {
    title: "Owner review of the cost change",
    description:
      "The resource owner needs to review the cost change and confirm whether it is expected.",
    nextStep:
      "Ask the resource owner to review the cost change and confirm whether it is expected.",
  },
  NO_ACTION: {
    title: "No action needed",
    description: "No configured rule found an issue for this cost snapshot.",
    nextStep: "No action is needed. Continue normal cost monitoring.",
  },
};

// Plain label for an action string returned by an audit record. Unknown
// values are shown unchanged.
export function actionLabel(action: string): string {
  switch (action) {
    case "TAGGING_FIX":
      return ACTION_LABELS.TAGGING_FIX;
    case "BUDGET_ESCALATION":
      return ACTION_LABELS.BUDGET_ESCALATION;
    case "INVESTIGATE_SPIKE":
      return ACTION_LABELS.INVESTIGATE_SPIKE;
    case "OWNER_REVIEW":
      return ACTION_LABELS.OWNER_REVIEW;
    case "NO_ACTION":
      return ACTION_LABELS.NO_ACTION;
    default:
      return action;
  }
}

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
