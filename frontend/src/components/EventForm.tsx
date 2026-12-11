import { useState } from "react";

import type { CostEvent } from "../types";

interface Props {
  busy: boolean;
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

export function EventForm({ busy, onSubmit }: Props) {
  const [form, setForm] = useState<FormState>(INITIAL);
  const [error, setError] = useState<string | null>(null);

  const update = (key: keyof FormState, value: string | boolean) => {
    setForm((current) => ({ ...current, [key]: value }));
  };

  const submit = async (submitEvent: React.FormEvent) => {
    submitEvent.preventDefault();
    setError(null);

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

    try {
      await onSubmit(payload);
    } catch (submitError) {
      setError(
        submitError instanceof Error ? submitError.message : "Submission failed",
      );
    }
  };

  return (
    <section className="card">
      <h2>Submit a cost event</h2>
      <p className="muted small">
        The workflow validates the input. Missing owner or tags are business
        findings, not validation errors.
      </p>
      <form className="event-form" onSubmit={submit}>
        <label>
          Resource ID
          <input
            value={form.resource_id}
            onChange={(event) => update("resource_id", event.target.value)}
            required
          />
        </label>
        <label>
          Resource name
          <input
            value={form.resource_name}
            onChange={(event) => update("resource_name", event.target.value)}
            required
          />
        </label>
        <label>
          Resource type
          <input
            value={form.resource_type}
            onChange={(event) => update("resource_type", event.target.value)}
            required
          />
        </label>
        <label>
          Period start
          <input
            type="date"
            value={form.cost_period_start}
            onChange={(event) => update("cost_period_start", event.target.value)}
            required
          />
        </label>
        <label>
          Period end
          <input
            type="date"
            value={form.cost_period_end}
            onChange={(event) => update("cost_period_end", event.target.value)}
            required
          />
        </label>
        <label>
          Baseline cost
          <input
            type="number"
            min="0"
            step="0.01"
            value={form.baseline_cost}
            onChange={(event) => update("baseline_cost", event.target.value)}
            required
          />
        </label>
        <label>
          Current cost
          <input
            type="number"
            min="0"
            step="0.01"
            value={form.current_cost}
            onChange={(event) => update("current_cost", event.target.value)}
            required
          />
        </label>
        <label>
          Budget threshold
          <input
            type="number"
            min="0.01"
            step="0.01"
            value={form.budget_threshold}
            onChange={(event) => update("budget_threshold", event.target.value)}
            required
          />
        </label>
        <label>
          Owner
          <input
            value={form.owner}
            placeholder="leave empty to test TAGGING_FIX"
            onChange={(event) => update("owner", event.target.value)}
          />
        </label>
        <label>
          Tag: environment
          <input
            value={form.environment}
            onChange={(event) => update("environment", event.target.value)}
          />
        </label>
        <label>
          Tag: team
          <input
            value={form.team}
            onChange={(event) => update("team", event.target.value)}
          />
        </label>
        <label>
          Tag: cost_center
          <input
            value={form.cost_center}
            onChange={(event) => update("cost_center", event.target.value)}
          />
        </label>
        <label>
          Change reference
          <input
            value={form.change_reference}
            placeholder="CHG-1234"
            onChange={(event) => update("change_reference", event.target.value)}
          />
        </label>
        <label className="checkbox">
          <input
            type="checkbox"
            checked={form.planned_change}
            onChange={(event) => update("planned_change", event.target.checked)}
          />
          Approved planned change
        </label>
        <label className="full">
          Change note
          <input
            value={form.change_note}
            onChange={(event) => update("change_note", event.target.value)}
          />
        </label>
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Running workflow..." : "Submit and run review"}
          </button>
        </div>
        {error ? <p className="note warning full">{error}</p> : null}
      </form>
    </section>
  );
}
