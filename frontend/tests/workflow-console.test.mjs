import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { after, test } from "node:test";

import { build } from "esbuild";

const root = path.resolve(import.meta.dirname, "..");
const outdir = await mkdtemp(path.join(tmpdir(), "aa014-console-test-"));
const outfile = path.join(outdir, "render.cjs");

// Bundle the console with the already installed esbuild and react-dom/server.
// No new test dependency is needed.
await build({
  stdin: {
    contents: `
      import React from "react";
      import { renderToStaticMarkup } from "react-dom/server";
      import { WorkflowConsole } from "./src/components/WorkflowConsole.tsx";

      export function render(workflow, policy) {
        return renderToStaticMarkup(
          React.createElement(WorkflowConsole, { workflow, policy }),
        );
      }
    `,
    resolveDir: root,
    loader: "tsx",
  },
  bundle: true,
  platform: "node",
  format: "cjs",
  jsx: "automatic",
  outfile,
  logLevel: "silent",
});

const { render } = createRequire(import.meta.url)(outfile);

after(async () => {
  await rm(outdir, { recursive: true, force: true });
});

const policy = {
  required_tags: ["environment", "team", "cost_center"],
  medium_variance_percent: 20,
  high_variance_percent: 50,
  max_period_days: 31,
  allow_automated_resource_shutdown: false,
};

const costEvent = {
  resource_id: "res-test-1",
  resource_name: "test-vm",
  resource_type: "Compute",
  subscription_id: null,
  currency: "USD",
  cost_period_start: "2026-11-01",
  cost_period_end: "2026-11-30",
  baseline_cost: 10000,
  current_cost: 18000,
  budget_threshold: 12000,
  owner: "team-a",
  tags: { environment: "prod", team: "a", cost_center: "cc1" },
  planned_change: false,
  change_reference: null,
  change_note: null,
};

const DOMAIN_AGENTS = [
  "Cost Intake Agent",
  "Variance Agent",
  "Ownership & Tagging Agent",
  "Budget & Change Agent",
];

function trace(step, agent, status) {
  return {
    step,
    agent,
    status,
    summary: `${agent} ${status.toLowerCase()}.`,
    output: null,
    started_at: "2026-11-30T10:00:00Z",
    duration_ms: 1.5,
  };
}

function makeWorkflow(overrides = {}) {
  return {
    workflow_id: "WF-TEST0001",
    scenario_id: null,
    status: "COMPLETED",
    cost_event: costEvent,
    validated_event: costEvent,
    validation_result: {
      is_valid: true,
      errors: [],
      warnings: [],
      checked_fields: [],
      period_days: 30,
    },
    variance_metrics: null,
    ownership_status: null,
    budget_flags: null,
    change_context: {},
    agent_outputs: [],
    final_recommendation: null,
    explanation: null,
    audit_reference: null,
    errors: [],
    submitted_at: "2026-11-30T10:00:00Z",
    completed_at: "2026-11-30T10:00:01Z",
    ...overrides,
  };
}

function stageChunk(html, title) {
  const steps = html.split('<li class="flow-step').slice(1);
  const step = steps.find((chunk) => chunk.includes(`<strong>${title}</strong>`));
  assert.ok(step, `stage "${title}" was not rendered`);
  return step.split("</li>")[0];
}

function stageStatus(html, title) {
  const chunk = stageChunk(html, title);
  const state = chunk.match(/^ ([a-z_]+)"/);
  const badge = chunk.match(/<span class="badge [^"]+">([^<]+)<\/span>/);
  assert.ok(state, `stage "${title}" has no state class`);
  assert.ok(badge, `stage "${title}" has no badge`);
  return { state: state[1], label: badge[1] };
}

function agentChunk(html, agentName) {
  const steps = html.split('<li class="agent-step').slice(1);
  const escapedName = agentName.replace(/&/g, "&amp;");
  const step = steps.find((chunk) =>
    chunk.includes(`<strong>${escapedName}</strong>`),
  );
  assert.ok(step, `agent "${agentName}" was not rendered`);
  return step.split("</li>")[0];
}

function agentBadge(html, agentName) {
  const chunk = agentChunk(html, agentName);
  const badge = chunk.match(/<span class="badge [^"]+">([^<]+)<\/span>/);
  assert.ok(badge, `agent "${agentName}" has no status badge`);
  return badge[1];
}

test("successful execution shows Domain agents as COMPLETED in order", () => {
  const html = render(
    makeWorkflow({
      agent_outputs: [
        trace(1, "Cost Intake Agent", "COMPLETED"),
        trace(2, "Variance Agent", "COMPLETED"),
        trace(3, "Ownership & Tagging Agent", "COMPLETED"),
        trace(4, "Budget & Change Agent", "COMPLETED"),
        trace(5, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "COMPLETED");
  assert.equal(domain.state, "completed");
  assert.match(
    stageChunk(html, "Domain agents"),
    /4 of 4 domain agents completed in order: Cost Intake Agent → Variance Agent → Ownership &amp; Tagging Agent → Budget &amp; Change Agent/,
  );
  for (const agent of DOMAIN_AGENTS) {
    assert.equal(agentBadge(html, agent), "COMPLETED");
  }
});

test("invalid input shows Domain agents as NOT EXECUTED", () => {
  const html = render(
    makeWorkflow({
      status: "INVALID_INPUT",
      validated_event: null,
      validation_result: {
        is_valid: false,
        errors: ["baseline_cost must be greater than zero."],
        warnings: [],
        checked_fields: [],
        period_days: 30,
      },
      agent_outputs: [
        trace(1, "Cost Intake Agent", "COMPLETED"),
        trace(2, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "NOT EXECUTED");
  assert.equal(domain.state, "not_executed");
  assert.match(
    stageChunk(html, "Domain agents"),
    /Input validation failed, so domain-agent analysis did not run/,
  );
  assert.equal(agentBadge(html, "Variance Agent"), "NOT EXECUTED");
  assert.equal(agentBadge(html, "Ownership & Tagging Agent"), "NOT EXECUTED");
  assert.equal(agentBadge(html, "Budget & Change Agent"), "NOT EXECUTED");
  assert.equal(agentBadge(html, "Cost Intake Agent"), "COMPLETED");
});

test("partial domain-agent failure shows PARTIALLY COMPLETED", () => {
  const html = render(
    makeWorkflow({
      status: "FAILED",
      agent_outputs: [
        trace(1, "Cost Intake Agent", "COMPLETED"),
        trace(2, "Variance Agent", "FAILED"),
        trace(3, "Ownership & Tagging Agent", "COMPLETED"),
        trace(4, "Budget & Change Agent", "COMPLETED"),
        trace(5, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "PARTIALLY COMPLETED");
  assert.equal(domain.state, "partially_completed");
  assert.match(
    stageChunk(html, "Domain agents"),
    /3 of 4 domain agents completed and 1 failed/,
  );
  assert.match(
    stageChunk(html, "Domain agents"),
    /Cost Intake Agent \(COMPLETED\) → Variance Agent \(FAILED\)/,
  );
  assert.equal(agentBadge(html, "Variance Agent"), "FAILED");
  assert.equal(agentBadge(html, "Ownership & Tagging Agent"), "COMPLETED");
});

test("total domain-agent failure shows FAILED", () => {
  const html = render(
    makeWorkflow({
      status: "FAILED",
      agent_outputs: [
        trace(1, "Cost Intake Agent", "FAILED"),
        trace(2, "Variance Agent", "FAILED"),
        trace(3, "Ownership & Tagging Agent", "FAILED"),
        trace(4, "Budget & Change Agent", "FAILED"),
        trace(5, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "FAILED");
  assert.equal(domain.state, "failed");
  assert.match(
    stageChunk(html, "Domain agents"),
    /No domain agent completed; 4 failed/,
  );
  for (const agent of DOMAIN_AGENTS) {
    assert.equal(agentBadge(html, agent), "FAILED");
  }
});

test("failed intake without completed domain agent shows FAILED, not NOT EXECUTED", () => {
  const html = render(
    makeWorkflow({
      status: "INVALID_INPUT",
      validated_event: null,
      validation_result: null,
      agent_outputs: [
        trace(1, "Cost Intake Agent", "FAILED"),
        trace(2, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "FAILED");
  assert.equal(domain.state, "failed");
});

test("no workflow shows Domain agents as IDLE", () => {
  const html = render(null, policy);
  const domain = stageStatus(html, "Domain agents");
  assert.equal(domain.label, "IDLE");
  assert.equal(domain.state, "idle");
  assert.match(html, /Context Builder initializes one run-scoped shared workflow context/);
});

test("console labels reconstructed input accurately and separates producers from recorders", () => {
  const html = render(
    makeWorkflow({
      agent_outputs: [
        trace(1, "Cost Intake Agent", "COMPLETED"),
        trace(2, "Variance Agent", "COMPLETED"),
        trace(3, "Ownership & Tagging Agent", "COMPLETED"),
        trace(4, "Budget & Change Agent", "COMPLETED"),
        trace(5, "FinOps Decision Agent", "COMPLETED"),
      ],
    }),
    policy,
  );

  assert.match(html, /Relevant input reconstructed from workflow context/);
  assert.match(html, /not a record of the exact input received at execution time/);
  assert.doesNotMatch(html, /Input used/);
  assert.match(html, /<th>Produced by<\/th>/);
  assert.match(html, /<th>Recorded by<\/th>/);
  assert.match(html, /Domain agents return structured outputs/);
  assert.match(html, /FinOps Decision Agent receives the WorkflowContext directly/);
  assert.doesNotMatch(html, /Every agent reads from it/);
  assert.doesNotMatch(html, /Reads from context/);
  assert.doesNotMatch(html, /Writes to context/);
});
