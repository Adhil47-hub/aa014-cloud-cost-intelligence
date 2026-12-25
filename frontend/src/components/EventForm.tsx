import { useRef, useState } from "react";

import type { CostEvent, FinOpsPolicy } from "../types";
import { formatMoney, formatSignedPercent } from "./ui";

interface Props {
  busy: boolean;
  policy: FinOpsPolicy | null;
  onSubmit: (event: CostEvent) => Promise<void>;
}

interface FormState {
  resource_id: string;
  resource_name: string;
  resource_type: string;
  cost_period_start: string;
  cost_period_end: string;
  baseline_cost: string;
  current_cost: string;
  budget_threshold: string;
  owner: string;
  environment: string;
  team: string;
  cost_center: string;
  planned_change: boolean;
  change_reference: string;
  change_note: string;
}

type RequiredField =
  | "resource_name"
  | "resource_id"
  | "resource_type"
  | "cost_period_start"
  | "cost_period_end"
  | "baseline_cost"
  | "current_cost"
  | "budget_threshold";

type FormErrors = Partial<Record<RequiredField, string>>;

const INITIAL: FormState = {
  resource_id: "res-custom-01",
  resource_name: "custom-service",
  resource_type: "Compute",
  cost_period_start: "2026-11-01",
  cost_period_end: "2026-11-30",
  baseline_cost: "10000",
  current_cost: "18000",
  budget_threshold: "15000",
  owner: "",
  environment: "production",
  team: "",
  cost_center: "",
  planned_change: false,
  change_reference: "",
  change_note: "",
};

const FIELD_IDS: Record<RequiredField, string> = {
  resource_name: "cost-resource-name",
  resource_id: "cost-resource-id",
  resource_type: "cost-resource-type",
  cost_period_start: "cost-period-start",
  cost_period_end: "cost-period-end",
  baseline_cost: "cost-baseline",
  current_cost: "cost-current",
  budget_threshold: "cost-budget",
};

const DAY_MS = 24 * 60 * 60 * 1000;

function parseDate(value: string): number | null {
  if (!value) {
    return null;
  }
  const parsed = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(parsed) ? parsed : null;
}

function validateForm(form: FormState, policy: FinOpsPolicy | null): FormErrors {
  const errors: FormErrors = {};

  if (!form.resource_name.trim()) {
    errors.resource_name = "Enter a resource name.";
  }
  if (!form.resource_id.trim()) {
    errors.resource_id = "Enter a resource ID.";
  }
  if (!form.resource_type.trim()) {
    errors.resource_type = "Enter a resource type.";
  }

  if (!form.cost_period_start) {
    errors.cost_period_start = "Choose a billing period start date.";
  }
  if (!form.cost_period_end) {
    errors.cost_period_end = "Choose a billing period end date.";
  } else if (form.cost_period_start) {
    const start = parseDate(form.cost_period_start);
    const end = parseDate(form.cost_period_end);
    if (start === null) {
      errors.cost_period_start = "Enter a valid billing period start date.";
    }
    if (end === null) {
      errors.cost_period_end = "Enter a valid billing period end date.";
    } else if (start !== null) {
      if (end < start) {
        errors.cost_period_end =
          "Billing period end must be on or after the start date.";
      } else if (policy) {
        const days = Math.round((end - start) / DAY_MS) + 1;
        if (days > policy.max_period_days) {
          errors.cost_period_end = `The review period can cover at most ${policy.max_period_days} days.`;
        }
      }
    }
  }

  if (!form.baseline_cost.trim()) {
    errors.baseline_cost = "Enter a baseline spend.";
  } else {
    const baseline = Number(form.baseline_cost);
    if (!Number.isFinite(baseline)) {
      errors.baseline_cost = "Enter a valid baseline spend.";
    } else if (baseline < 0) {
      errors.baseline_cost = "Baseline spend cannot be negative.";
    } else if (baseline === 0) {
      errors.baseline_cost = "Baseline spend must be greater than zero.";
    }
  }

  if (!form.current_cost.trim()) {
    errors.current_cost = "Enter a current spend.";
  } else {
    const current = Number(form.current_cost);
    if (!Number.isFinite(current)) {
      errors.current_cost = "Enter a valid current spend.";
    } else if (current < 0) {
      errors.current_cost = "Current spend cannot be negative.";
    }
  }

  if (!form.budget_threshold.trim()) {
    errors.budget_threshold = "Enter a budget threshold.";
  } else {
    const budget = Number(form.budget_threshold);
    if (!Number.isFinite(budget)) {
      errors.budget_threshold = "Enter a valid budget threshold.";
    } else if (budget <= 0) {
      errors.budget_threshold = "Budget threshold must be greater than zero.";
    }
  }

  return errors;
}

function submissionErrorMessage(error: unknown): string {
  if (!(error instanceof Error)) {
    return "The cost review could not be run. Check the snapshot and try again.";
  }
  const message = error.message.trim();
  if (!message) {
    return "The cost review could not be run. Check the snapshot and try again.";
  }
  if (message === "Failed to fetch" || message.includes("NetworkError")) {
    return "Cannot reach the API. Check your connection and try again.";
  }
  if (message.startsWith("[")) {
    try {
      const parsed: unknown = JSON.parse(message);
      if (Array.isArray(parsed) && parsed.length > 0) {
        const first = parsed[0] as { msg?: unknown };
        if (typeof first?.msg === "string" && first.msg.trim()) {
          return `The snapshot could not be validated: ${first.msg.trim()}`;
        }
      }
    } catch {
      /* fall through to the general validation message */
    }
    return "The snapshot could not be validated. Check the fields and try again.";
  }
  return `The cost review could not be run: ${message}`;
}

export function EventForm({ busy, policy, onSubmit }: Props) {
  const [form, setForm] = useState<FormState>(INITIAL);
  const [errors, setErrors] = useState<FormErrors>({});
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);
  const isBusy = busy || submitting;

  const update = (key: keyof FormState, value: string | boolean) => {
    setForm((current) => ({ ...current, [key]: value }));
    setError(null);
    setErrors((current) => {
      if (!(key in current)) {
        return current;
      }
      const next = { ...current };
      delete next[key as RequiredField];
      return next;
    });
  };

  const submit = async (submitEvent: React.FormEvent) => {
    submitEvent.preventDefault();
    if (submitLock.current || busy) {
      return;
    }
    setError(null);

    const validationErrors = validateForm(form, policy);
    setErrors(validationErrors);
    const firstInvalid = (Object.keys(validationErrors) as RequiredField[])[0];
    if (firstInvalid) {
      document.getElementById(FIELD_IDS[firstInvalid])?.focus();
      return;
    }

    submitLock.current = true;
    setSubmitting(true);
    try {
      const tags: Record<string, string> = {};
      for (const key of ["environment", "team", "cost_center"] as const) {
        if (form[key].trim()) {
          tags[key] = form[key].trim();
        }
      }

      const payload: CostEvent = {
        resource_id: form.resource_id,
        resource_name: form.resource_name,
        resource_type: form.resource_type,
        subscription_id: "sub-custom",
        currency: "USD",
        cost_period_start: form.cost_period_start,
        cost_period_end: form.cost_period_end,
        baseline_cost: Number(form.baseline_cost),
        current_cost: Number(form.current_cost),
        budget_threshold: Number(form.budget_threshold),
        owner: form.owner.trim() ? form.owner.trim() : null,
        tags,
        planned_change: form.planned_change,
        change_reference: form.change_reference.trim()
          ? form.change_reference.trim()
          : null,
        change_note: form.change_note.trim() ? form.change_note.trim() : null,
      };

      await onSubmit(payload);
    } catch (submitError) {
      setError(submissionErrorMessage(submitError));
    } finally {
      submitLock.current = false;
      setSubmitting(false);
    }
  };

  const baselineNumber =
    form.baseline_cost.trim() === "" ? null : Number(form.baseline_cost);
  const currentNumber =
    form.current_cost.trim() === "" ? null : Number(form.current_cost);
  const budgetNumber =
    form.budget_threshold.trim() === "" ? null : Number(form.budget_threshold);

  const baselineForDisplay =
    baselineNumber !== null &&
    Number.isFinite(baselineNumber) &&
    baselineNumber >= 0
      ? baselineNumber
      : null;
  const currentForDisplay =
    currentNumber !== null &&
    Number.isFinite(currentNumber) &&
    currentNumber >= 0
      ? currentNumber
      : null;
  const budgetForDisplay =
    budgetNumber !== null && Number.isFinite(budgetNumber) && budgetNumber > 0
      ? budgetNumber
      : null;

  const variancePercent =
    baselineForDisplay !== null &&
    baselineForDisplay > 0 &&
    currentForDisplay !== null
      ? ((currentForDisplay - baselineForDisplay) / baselineForDisplay) * 100
      : null;

  const enteredTags = [
    { label: "Team", value: form.team.trim() },
    { label: "Environment", value: form.environment.trim() },
    { label: "Cost centre", value: form.cost_center.trim() },
  ].filter((tag) => tag.value.length > 0);

  const periodSummary =
    form.cost_period_start || form.cost_period_end
      ? `${form.cost_period_start || "Not set"} to ${form.cost_period_end || "Not set"}`
      : "Not entered";

  return (
    <section className="card">
      <h2>Enter a cost snapshot</h2>
      <p className="muted small">
        Fields marked * are required. Missing owner or tags do not block a
        review because the workflow reports them as findings.
      </p>
      <form
        className="event-form"
        onSubmit={submit}
        noValidate
        aria-busy={isBusy}
      >
        <fieldset className="form-fields" disabled={isBusy}>
          <div className="form-section">
            <h3 className="form-section-title">Resource information</h3>
            <p className="form-section-intro muted small">
              Identify the cloud resource for this review.
            </p>
            <div className="form-grid">
              <label className="form-field">
                <span className="form-field-label">
                  Resource name
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-resource-name"
                  type="text"
                  value={form.resource_name}
                  onChange={(event) =>
                    update("resource_name", event.target.value)
                  }
                  placeholder="e.g. prod-api-cluster"
                  aria-required="true"
                  aria-invalid={errors.resource_name ? true : undefined}
                  aria-describedby={
                    errors.resource_name
                      ? "cost-resource-name-error"
                      : undefined
                  }
                />
                {errors.resource_name ? (
                  <span
                    className="field-error"
                    id="cost-resource-name-error"
                    role="alert"
                  >
                    {errors.resource_name}
                  </span>
                ) : null}
              </label>

              <label className="form-field">
                <span className="form-field-label">
                  Resource ID
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-resource-id"
                  type="text"
                  value={form.resource_id}
                  onChange={(event) => update("resource_id", event.target.value)}
                  placeholder="e.g. res-prod-api-01"
                  aria-required="true"
                  aria-invalid={errors.resource_id ? true : undefined}
                  aria-describedby={
                    errors.resource_id ? "cost-resource-id-error" : undefined
                  }
                />
                {errors.resource_id ? (
                  <span
                    className="field-error"
                    id="cost-resource-id-error"
                    role="alert"
                  >
                    {errors.resource_id}
                  </span>
                ) : null}
              </label>

              <label className="form-field">
                <span className="form-field-label">
                  Resource type
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-resource-type"
                  type="text"
                  value={form.resource_type}
                  onChange={(event) =>
                    update("resource_type", event.target.value)
                  }
                  placeholder="e.g. Compute, Storage, Database"
                  aria-required="true"
                  aria-invalid={errors.resource_type ? true : undefined}
                  aria-describedby={
                    errors.resource_type
                      ? "cost-resource-type-error"
                      : undefined
                  }
                />
                {errors.resource_type ? (
                  <span
                    className="field-error"
                    id="cost-resource-type-error"
                    role="alert"
                  >
                    {errors.resource_type}
                  </span>
                ) : null}
              </label>

              <div className="field form-readonly">
                <span className="field-label">Subscription</span>
                <span className="field-value">sub-custom</span>
                <span className="field-hint">
                  Fixed reference for custom reviews.
                </span>
              </div>
            </div>
          </div>

          <div className="form-section">
            <h3 className="form-section-title">Review period and spend</h3>
            <p className="form-section-intro muted small">
              Enter the billing period and the USD spend for that period.
            </p>
            <div className="form-grid">
              <label className="form-field">
                <span className="form-field-label">
                  Billing period start
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-period-start"
                  type="date"
                  value={form.cost_period_start}
                  onChange={(event) =>
                    update("cost_period_start", event.target.value)
                  }
                  aria-required="true"
                  aria-invalid={errors.cost_period_start ? true : undefined}
                  aria-describedby={
                    errors.cost_period_start
                      ? "cost-period-start-error"
                      : undefined
                  }
                />
                {errors.cost_period_start ? (
                  <span
                    className="field-error"
                    id="cost-period-start-error"
                    role="alert"
                  >
                    {errors.cost_period_start}
                  </span>
                ) : null}
              </label>

              <label className="form-field">
                <span className="form-field-label">
                  Billing period end
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-period-end"
                  type="date"
                  value={form.cost_period_end}
                  onChange={(event) =>
                    update("cost_period_end", event.target.value)
                  }
                  aria-required="true"
                  aria-invalid={errors.cost_period_end ? true : undefined}
                  aria-describedby={
                    errors.cost_period_end
                      ? "cost-period-end-error"
                      : undefined
                  }
                />
                {errors.cost_period_end ? (
                  <span
                    className="field-error"
                    id="cost-period-end-error"
                    role="alert"
                  >
                    {errors.cost_period_end}
                  </span>
                ) : (
                  <span className="form-hint">
                    {policy
                      ? `Maximum period: ${policy.max_period_days} days.`
                      : "Must be on or after the start date."}
                  </span>
                )}
              </label>

              <label className="form-field">
                <span className="form-field-label">
                  Baseline spend (USD)
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-baseline"
                  type="number"
                  min="0"
                  step="0.01"
                  inputMode="decimal"
                  value={form.baseline_cost}
                  onChange={(event) =>
                    update("baseline_cost", event.target.value)
                  }
                  placeholder="e.g. 10000"
                  aria-required="true"
                  aria-invalid={errors.baseline_cost ? true : undefined}
                  aria-describedby={
                    errors.baseline_cost ? "cost-baseline-error" : undefined
                  }
                />
                {errors.baseline_cost ? (
                  <span
                    className="field-error"
                    id="cost-baseline-error"
                    role="alert"
                  >
                    {errors.baseline_cost}
                  </span>
                ) : (
                  <span className="form-hint">
                    Expected spend for the period.
                  </span>
                )}
              </label>

              <label className="form-field">
                <span className="form-field-label">
                  Current spend (USD)
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-current"
                  type="number"
                  min="0"
                  step="0.01"
                  inputMode="decimal"
                  value={form.current_cost}
                  onChange={(event) =>
                    update("current_cost", event.target.value)
                  }
                  placeholder="e.g. 18000"
                  aria-required="true"
                  aria-invalid={errors.current_cost ? true : undefined}
                  aria-describedby={
                    errors.current_cost ? "cost-current-error" : undefined
                  }
                />
                {errors.current_cost ? (
                  <span
                    className="field-error"
                    id="cost-current-error"
                    role="alert"
                  >
                    {errors.current_cost}
                  </span>
                ) : (
                  <span className="form-hint">Actual spend for the period.</span>
                )}
              </label>
            </div>
          </div>

          <div className="form-section">
            <h3 className="form-section-title">Budget</h3>
            <p className="form-section-intro muted small">
              Enter the budget for this resource and period.
            </p>
            <div className="form-grid">
              <label className="form-field">
                <span className="form-field-label">
                  Budget threshold (USD)
                  <span className="required-marker" aria-hidden="true">
                    *
                  </span>
                </span>
                <input
                  id="cost-budget"
                  type="number"
                  min="0.01"
                  step="0.01"
                  inputMode="decimal"
                  value={form.budget_threshold}
                  onChange={(event) =>
                    update("budget_threshold", event.target.value)
                  }
                  placeholder="e.g. 15000"
                  aria-required="true"
                  aria-invalid={errors.budget_threshold ? true : undefined}
                  aria-describedby={
                    errors.budget_threshold ? "cost-budget-error" : undefined
                  }
                />
                {errors.budget_threshold ? (
                  <span
                    className="field-error"
                    id="cost-budget-error"
                    role="alert"
                  >
                    {errors.budget_threshold}
                  </span>
                ) : (
                  <span className="form-hint">Must be greater than zero.</span>
                )}
              </label>
            </div>
          </div>

          <div className="form-section">
            <h3 className="form-section-title">
              Ownership and allocation
            </h3>
            <p className="form-section-intro muted small">
              Optional. Leave blank if not known. Missing owner or tags are
              reported as findings, not input errors.
            </p>
            <div className="form-grid">
              <label className="form-field">
                <span className="form-field-label">Accountable owner</span>
                <input
                  type="text"
                  value={form.owner}
                  onChange={(event) => update("owner", event.target.value)}
                  placeholder="Team or person responsible"
                />
              </label>

              <label className="form-field">
                <span className="form-field-label">Team tag</span>
                <input
                  type="text"
                  value={form.team}
                  onChange={(event) => update("team", event.target.value)}
                  placeholder="e.g. platform-engineering"
                />
              </label>

              <label className="form-field">
                <span className="form-field-label">Environment tag</span>
                <input
                  type="text"
                  value={form.environment}
                  onChange={(event) => update("environment", event.target.value)}
                  placeholder="e.g. production"
                />
              </label>

              <label className="form-field">
                <span className="form-field-label">Cost centre tag</span>
                <input
                  type="text"
                  value={form.cost_center}
                  onChange={(event) =>
                    update("cost_center", event.target.value)
                  }
                  placeholder="e.g. CC-101"
                />
              </label>
            </div>
          </div>

          <div className="form-section">
            <h3 className="form-section-title">Planned change</h3>
            <p className="form-section-intro muted small">
              Record an approved planned change if one covers this period.
            </p>
            <div className="form-grid">
              <label className="form-field checkbox-field">
                <input
                  type="checkbox"
                  checked={form.planned_change}
                  onChange={(event) =>
                    update("planned_change", event.target.checked)
                  }
                />
                <span>Approved planned change</span>
              </label>

              <label className="form-field">
                <span className="form-field-label">Change reference</span>
                <input
                  type="text"
                  value={form.change_reference}
                  onChange={(event) =>
                    update("change_reference", event.target.value)
                  }
                  placeholder="e.g. CHG-1234"
                />
              </label>

              <label className="form-field full">
                <span className="form-field-label">Change note</span>
                <input
                  type="text"
                  value={form.change_note}
                  onChange={(event) => update("change_note", event.target.value)}
                  placeholder="Short description of the approved change"
                />
              </label>
            </div>
          </div>
        </fieldset>

        <div className="form-preview">
          <h3 className="form-section-title">Review preview</h3>
          <p className="muted small">
            This summary shows the snapshot that will be submitted for review.
          </p>
          <dl className="preview-list">
            <div>
              <dt>Resource</dt>
              <dd>
                {form.resource_name.trim() || "Not entered"}
                {form.resource_id.trim() ? ` · ${form.resource_id.trim()}` : ""}
              </dd>
            </div>
            <div>
              <dt>Type and subscription</dt>
              <dd>
                {form.resource_type.trim() || "Not entered"} · sub-custom · USD
              </dd>
            </div>
            <div>
              <dt>Billing period</dt>
              <dd>{periodSummary}</dd>
            </div>
            <div>
              <dt>Baseline spend</dt>
              <dd>
                {baselineForDisplay !== null
                  ? formatMoney(baselineForDisplay, "USD")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Current spend</dt>
              <dd>
                {currentForDisplay !== null
                  ? formatMoney(currentForDisplay, "USD")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Change from baseline</dt>
              <dd>
                {variancePercent !== null
                  ? formatSignedPercent(variancePercent)
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Budget threshold</dt>
              <dd>
                {budgetForDisplay !== null
                  ? formatMoney(budgetForDisplay, "USD")
                  : "—"}
              </dd>
            </div>
            <div>
              <dt>Accountable owner</dt>
              <dd>{form.owner.trim() || "Not recorded"}</dd>
            </div>
            <div>
              <dt>Allocation tags</dt>
              <dd>
                {enteredTags.length > 0
                  ? enteredTags
                      .map((tag) => `${tag.label}: ${tag.value}`)
                      .join(" · ")
                  : "None entered"}
              </dd>
            </div>
            <div>
              <dt>Planned change</dt>
              <dd>
                {form.planned_change
                  ? `Yes${
                      form.change_reference.trim()
                        ? ` (${form.change_reference.trim()})`
                        : " (no reference)"
                    }`
                  : "No"}
              </dd>
            </div>
          </dl>
        </div>

        <div className="form-actions">
          <button type="submit" className="primary" disabled={isBusy}>
            {isBusy ? "Running cost review..." : "Run Cost Review"}
          </button>
          {isBusy ? (
            <span className="muted small form-status" role="status">
              Reviewing the snapshot. This can take a few seconds.
            </span>
          ) : (
            <span className="muted small form-status">
              Backend validation runs after submission.
            </span>
          )}
        </div>
        {error ? (
          <p className="note warning" role="alert">
            {error}
          </p>
        ) : null}
      </form>
    </section>
  );
}
