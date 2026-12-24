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
      import { ReviewResult } from "./src/components/ReviewResult.tsx";
      import { WorkflowConsole } from "./src/components/WorkflowConsole.tsx";

      export function render(workflow, policy) {
        return renderToStaticMarkup(
          React.createElement(WorkflowConsole, { workflow, policy }),
        );
      }

      export function renderResult(workflow) {
        return renderToStaticMarkup(
          React.createElement(ReviewResult, {
            workflow,
            onSelectAudit: () => {},
          }),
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

const { render, renderResult } = createRequire(import.meta.url)(outfile);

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

function explanationWithLlm(llm) {
  return {
    headline: "1 recommendation for res-test-1: OWNER_REVIEW.",
    narrative: ["Agents executed: Cost Intake Agent, Variance Agent."],
    rule_reasons: ["R06: explained by an approved planned change."],
    evidence: [],
    limitations: [],
    guardrails: ["No automated shutdown."],
    llm,
  };
}

const llmBase = {
  llm_used: true,
  provider: "gemini",
  model: "gemini-3.5-flash-lite",
  status: "SUCCESS",
  fallback_used: false,
  validation_status: "PASSED",
  duration_ms: 12.5,
  error_category: null,
};

const llmContent = {
  summary: "The deterministic route is normal_review_path.",
  reasons: ["R06 records an approved planned change."],
  investigation_summary: "No investigation follow-up applies.",
};

test("LLM-enhanced explanation shows completed enhancement stage", () => {
  const html = render(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        content: llmContent,
      }),
    }),
    policy,
  );

  const stage = stageStatus(html, "LLM explanation enhancement");
  assert.equal(stage.label, "COMPLETED");
  assert.equal(stage.state, "completed");
  assert.match(
    stageChunk(html, "LLM explanation enhancement"),
    /LLM-enhanced explanation from gemini \(gemini-3\.5-flash-lite\)/,
  );
  assert.match(
    stageChunk(html, "LLM explanation enhancement"),
    /The deterministic fields are unchanged/,
  );
});

test("disabled LLM shows the enhancement stage as NOT EXECUTED", () => {
  const html = render(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "DISABLED",
        validation_status: "NOT_RUN",
        duration_ms: 0,
        content: null,
      }),
    }),
    policy,
  );

  const stage = stageStatus(html, "LLM explanation enhancement");
  assert.equal(stage.label, "NOT EXECUTED");
  assert.match(stageChunk(html, "LLM explanation enhancement"), /LLM disabled/);
});

test("LLM fallback shows FAILED with deterministic fallback", () => {
  const html = render(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "UNAVAILABLE",
        fallback_used: true,
        validation_status: "NOT_RUN",
        error_category: "TIMEOUT",
        content: null,
      }),
    }),
    policy,
  );

  const stage = stageStatus(html, "LLM explanation enhancement");
  assert.equal(stage.label, "FAILED");
  assert.equal(stage.state, "failed");
  assert.match(
    stageChunk(html, "LLM explanation enhancement"),
    /Deterministic fallback used: LLM status UNAVAILABLE \(TIMEOUT\)/,
  );
});

test("LLM-enhanced review result shows enhanced text and keeps the deterministic explanation", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        content: llmContent,
      }),
    }),
  );

  assert.match(html, /LLM-enhanced/);
  assert.match(html, /The deterministic route is normal_review_path\./);
  assert.match(html, /R06 records an approved planned change\./);
  assert.match(html, /No investigation follow-up applies\./);
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.match(
    html,
    /did not change the recommendation, rules, route, priority, score, evidence or actions/,
  );
});

test("LLM fallback review result shows fallback status and no enhanced text", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "INVALID_OUTPUT",
        fallback_used: true,
        validation_status: "FAILED",
        error_category: "MALFORMED_JSON",
        content: null,
      }),
    }),
  );

  assert.match(html, /Deterministic fallback/);
  assert.match(html, /INVALID_OUTPUT \(MALFORMED_JSON\)/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});

test("disabled LLM review result shows LLM disabled and deterministic explanation", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "DISABLED",
        validation_status: "NOT_RUN",
        duration_ms: 0,
        content: null,
      }),
    }),
  );

  assert.match(html, /LLM disabled/);
  assert.match(html, /The deterministic explanation is shown\./);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});

test("skipped LLM console stage shows NOT EXECUTED with skipped detail", () => {
  const html = render(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "SKIPPED",
        fallback_used: false,
        validation_status: "NOT_RUN",
        duration_ms: 0,
        content: null,
      }),
    }),
    policy,
  );

  const stage = stageStatus(html, "LLM explanation enhancement");
  assert.equal(stage.label, "NOT EXECUTED");
  assert.equal(stage.state, "not_executed");
  assert.match(
    stageChunk(html, "LLM explanation enhancement"),
    /LLM enhancement skipped for this workflow/,
  );
});

test("UNAVAILABLE review result shows fallback and deterministic explanation", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "UNAVAILABLE",
        fallback_used: true,
        validation_status: "NOT_RUN",
        error_category: "TIMEOUT",
        content: null,
      }),
    }),
  );

  assert.match(html, /Deterministic fallback/);
  assert.match(html, /UNAVAILABLE \(TIMEOUT\)/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});

test("FAILED AUTH_ERROR review result shows fallback and deterministic explanation", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "FAILED",
        fallback_used: true,
        validation_status: "NOT_RUN",
        error_category: "AUTH_ERROR",
        content: null,
      }),
    }),
  );

  assert.match(html, /Deterministic fallback/);
  assert.match(html, /FAILED \(AUTH_ERROR\)/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});

test("SUCCESS with null content does not show an LLM-enhanced badge or text", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        status: "SUCCESS",
        content: null,
      }),
    }),
  );

  assert.doesNotMatch(html, /LLM-enhanced/);
  assert.match(html, /valid enhanced content is missing/);
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});

test("SKIPPED review result shows skipped status and deterministic explanation", () => {
  const html = renderResult(
    makeWorkflow({
      explanation: explanationWithLlm({
        ...llmBase,
        llm_used: false,
        status: "SKIPPED",
        fallback_used: false,
        validation_status: "NOT_RUN",
        duration_ms: 0,
        content: null,
      }),
    }),
  );

  assert.match(html, /LLM skipped/);
  assert.match(html, /The deterministic explanation is shown\./);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM-enhanced summary/);
});
