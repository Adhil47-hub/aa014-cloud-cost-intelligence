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
      import { RecentReviews } from "./src/components/RecentReviews.tsx";
      import { AuditDetail, AuditTrail } from "./src/components/AuditTrail.tsx";

      export function renderRecent(props) {
        return renderToStaticMarkup(React.createElement(RecentReviews, props));
      }

      export function renderAuditTrail(props) {
        return renderToStaticMarkup(React.createElement(AuditTrail, props));
      }

      export function renderAuditDetail(record) {
        return renderToStaticMarkup(
          React.createElement(AuditDetail, { record, onClear: () => {} }),
        );
      }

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
  define: { "import.meta.env": "{}" },
  outfile,
  logLevel: "silent",
});

const { render, renderResult, renderRecent, renderAuditTrail, renderAuditDetail } =
  createRequire(import.meta.url)(outfile);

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

  assert.match(html, /The deterministic route is normal_review_path\./);
  assert.match(html, /R06 records an approved planned change\./);
  assert.match(html, /No investigation follow-up applies\./);
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /gemini/i);
  assert.doesNotMatch(html, /LLM/);
  assert.doesNotMatch(html, /technical-details/);
});

test("LLM fallback review result shows a business message and no technical status", () => {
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

  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The deterministic explanation is shown below\./,
  );
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(
    html,
    /INVALID_OUTPUT|MALFORMED_JSON|Deterministic fallback/,
  );
  assert.doesNotMatch(html, /gemini/i);
  assert.doesNotMatch(html, /LLM/);
});

test("disabled LLM review result shows a business message and deterministic explanation", () => {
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

  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The deterministic explanation is shown below\./,
  );
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM disabled|DISABLED/);
  assert.doesNotMatch(html, /LLM/);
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

test("UNAVAILABLE review result shows a business message and deterministic explanation", () => {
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

  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The deterministic explanation is shown below\./,
  );
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /UNAVAILABLE|TIMEOUT|Deterministic fallback/);
  assert.doesNotMatch(html, /LLM/);
});

test("FAILED AUTH_ERROR review result shows a business message and deterministic explanation", () => {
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

  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The deterministic explanation is shown below\./,
  );
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /AUTH_ERROR|FAILED|Deterministic fallback/);
  assert.doesNotMatch(html, /LLM/);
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
  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The standard explanation is shown below\./,
  );
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /SUCCESS/);
  assert.doesNotMatch(html, /LLM/);
});

test("SKIPPED review result shows a business message and deterministic explanation", () => {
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

  assert.match(
    html,
    /A clearer plain-language summary is not available for this review\. The deterministic explanation is shown below\./,
  );
  assert.match(html, /Deterministic explanation/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /LLM skipped|SKIPPED/);
  assert.doesNotMatch(html, /LLM/);
});

function recommendedDecision(actions, overrides = {}) {
  return {
    decision_status: "RECOMMENDED",
    is_actionable: true,
    actions,
    triggered_rules: ["R01_OWNER_MISSING"],
    reasons: ["R01_OWNER_MISSING: No owner is recorded."],
    evidence: [],
    rule_evaluations: [
      {
        rule_id: "R01_OWNER_MISSING",
        description: "Resource has no recorded owner.",
        triggered: true,
        action: "TAGGING_FIX",
        reason: "No owner is recorded for res-test-1.",
      },
    ],
    priority: "HIGH",
    score: 95,
    guardrails: [
      "G01: This workflow only recommends a review route. It never shuts down, resizes, stops or otherwise modifies a cloud resource.",
    ],
    automated_shutdown: false,
    ...overrides,
  };
}

test("simultaneous findings show every action and next step in backend order", () => {
  const html = renderResult(
    makeWorkflow({
      final_recommendation: recommendedDecision([
        "TAGGING_FIX",
        "BUDGET_ESCALATION",
        "INVESTIGATE_SPIKE",
      ]),
      explanation: explanationWithLlm({
        ...llmBase,
        content: llmContent,
      }),
    }),
  );

  assert.match(html, /Cost Review Result/);
  assert.match(html, /priority-badge">High</);

  const titles = [
    "Fix ownership and allocation tags",
    "Escalate the budget breach",
    "Investigate the unexplained cost increase",
  ];
  let previous = -1;
  for (const title of titles) {
    const index = html.indexOf(title);
    assert.ok(index > previous, `expected "${title}" in backend action order`);
    previous = index;
  }
  assert.match(
    html,
    /Assign an owner and add the missing allocation tags, then review again\./,
  );
  assert.match(
    html,
    /Escalate the budget breach to the appropriate budget owner\./,
  );
  assert.match(
    html,
    /Investigate the unexplained cost increase with the resource owner\./,
  );
  assert.match(
    html,
    /This is a recommendation\. No cloud resource or budget is automatically changed\./,
  );
  assert.match(html, /Why this recommendation\?/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
  assert.doesNotMatch(html, /gemini-3\.5-flash-lite/);
});

test("invalid input shows the validation outcome and no recommendation", () => {
  const html = renderResult(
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
      final_recommendation: {
        decision_status: "INVALID_INPUT",
        is_actionable: false,
        actions: [],
        triggered_rules: ["R00_INPUT_VALIDATION_FAILED"],
        reasons: [
          "R00_INPUT_VALIDATION_FAILED: baseline_cost must be greater than zero.",
        ],
        evidence: [],
        rule_evaluations: [],
        priority: "LOW",
        score: 0,
        guardrails: [],
        automated_shutdown: false,
      },
      explanation: null,
    }),
  );

  assert.match(html, /Input validation failed/);
  assert.match(html, /baseline_cost must be greater than zero\./);
  assert.doesNotMatch(html, /What to do next/);
  assert.doesNotMatch(html, /Fix ownership and allocation tags/);
});

test("incomplete workflow is clearly distinguished from a completed review", () => {
  const html = renderResult(
    makeWorkflow({
      status: "PENDING",
      final_recommendation: null,
      explanation: null,
    }),
  );

  assert.match(html, /Cost Review Result/);
  assert.match(html, /Review incomplete/);
  assert.match(html, /no recommendation is available/i);
  assert.doesNotMatch(html, /What to do next/);
  assert.doesNotMatch(html, /Fix ownership and allocation tags/);
});

function makeSummary(overrides = {}) {
  return {
    workflow_id: "WF-OLD",
    scenario_id: null,
    resource_id: "res-1",
    resource_name: "vm-old",
    status: "COMPLETED",
    decision_status: "RECOMMENDED",
    actions: ["OWNER_REVIEW"],
    priority: "MEDIUM",
    triggered_rules: ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"],
    submitted_at: "2026-12-01T10:00:00Z",
    completed_at: "2026-12-01T10:00:01Z",
    audit_reference: "AUD-WF-OLD",
    ...overrides,
  };
}

const recentProps = {
  loading: false,
  error: null,
  openingId: null,
  selectedWorkflowId: null,
  onOpen: () => {},
  onRefresh: () => {},
  onStartReview: () => {},
};

test("recent reviews sorts newest first, uses plain labels, and states the in-memory limit", () => {
  const html = renderRecent({
    ...recentProps,
    summaries: [
      makeSummary({
        workflow_id: "WF-OLDEST",
        resource_name: "old-vm",
        submitted_at: "2026-12-01T08:00:00Z",
        completed_at: "2026-12-01T08:00:01Z",
      }),
      makeSummary({
        workflow_id: "WF-NEWEST",
        resource_name: "new-vm",
        submitted_at: "2026-12-03T08:00:00Z",
        completed_at: "2026-12-03T08:00:01Z",
      }),
      makeSummary({
        workflow_id: "WF-INVALID",
        resource_name: "bad-vm",
        status: "INVALID_INPUT",
        decision_status: "INVALID_INPUT",
        actions: [],
        submitted_at: "2026-12-02T10:00:00Z",
        completed_at: "2026-12-02T10:00:01Z",
      }),
      makeSummary({
        workflow_id: "WF-PENDING",
        resource_name: "pending-vm",
        status: "PENDING",
        decision_status: null,
        actions: [],
        completed_at: null,
        submitted_at: "2026-12-02T12:00:00Z",
      }),
    ],
  });

  const newest = html.indexOf("new-vm");
  const pending = html.indexOf("pending-vm");
  const invalid = html.indexOf("bad-vm");
  const oldest = html.indexOf("old-vm");
  assert.ok(newest > -1, "newest review was not rendered");
  assert.ok(newest < pending && pending < invalid && invalid < oldest);
  assert.match(
    html,
    /Review history is held in memory for this server session and clears when the API restarts\./,
  );
  assert.match(html, /not private user history/);
  assert.match(html, /Completed/);
  assert.match(html, /Input validation failed/);
  assert.match(html, /Pending/);
  assert.match(html, /Owner review/);
  assert.match(html, /Open Review/);
  assert.doesNotMatch(html, /OWNER_REVIEW/);
  assert.doesNotMatch(html, /INVALID_INPUT/);
});

test("recent reviews shows loading, error, empty, opening, and selected states", () => {
  const loadingHtml = renderRecent({
    ...recentProps,
    loading: true,
    summaries: [],
  });
  assert.match(loadingHtml, /Loading recent reviews\.\.\./);
  assert.match(loadingHtml, /Review history is held in memory/);

  const errorHtml = renderRecent({
    ...recentProps,
    error: "Unknown workflow WF-GONE",
    summaries: [],
  });
  assert.match(errorHtml, /Cannot load recent reviews: Unknown workflow WF-GONE/);
  assert.match(errorHtml, /role="alert"/);

  const emptyHtml = renderRecent({ ...recentProps, summaries: [] });
  assert.match(emptyHtml, /No reviews yet/);
  assert.match(emptyHtml, /Start a Cost Review/);

  const openingHtml = renderRecent({
    ...recentProps,
    openingId: "WF-OLD",
    summaries: [makeSummary()],
  });
  assert.match(openingHtml, /Opening\.\.\./);
  assert.match(openingHtml, /disabled/);

  const selectedHtml = renderRecent({
    ...recentProps,
    selectedWorkflowId: "WF-OLD",
    summaries: [makeSummary()],
  });
  assert.match(selectedHtml, /review-history-item selected/);
  assert.match(selectedHtml, /Selected/);
});

function makeAuditRecord(overrides = {}) {
  return {
    audit_id: "AUD-WF-TEST0001",
    workflow_id: "WF-TEST0001",
    scenario_id: "A_EXPECTED_GROWTH",
    executed_at: "2026-11-30T10:00:02Z",
    input_reference: { cost_event: costEvent },
    input_hash: "abc123",
    policy: { required_tags: ["team"] },
    agent_sequence: ["Cost Intake Agent", "Variance Agent"],
    agent_outputs: {
      "Cost Intake Agent": {
        step: 1,
        status: "COMPLETED",
        summary: "Validated input.",
        output: { is_valid: true },
        duration_ms: 2.5,
      },
    },
    triggered_rules: ["R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE"],
    final_actions: ["OWNER_REVIEW"],
    explanation_summary: "1 recommendation for res-test-1: OWNER_REVIEW.",
    errors: [],
    fallback_status: "NONE",
    status: "COMPLETED",
    route: {
      condition: "decision_status",
      route: "normal_review_path",
      destination: "explanation",
      reason: "Valid recommendation produced.",
    },
    llm: llmBase,
    ...overrides,
  };
}

test("audit detail shows workflow reference, sequence, outputs, rules, recommendation, routing, and safe metadata", () => {
  const html = renderAuditDetail(makeAuditRecord());

  assert.match(html, /Audit record detail/);
  assert.match(html, /AUD-WF-TEST0001/);
  assert.match(html, /WF-TEST0001/);
  assert.match(html, /A_EXPECTED_GROWTH/);
  assert.match(html, /Completed/);
  assert.match(html, /Cost Intake Agent/);
  assert.match(html, /Validated input\./);
  assert.match(html, /R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE/);
  assert.match(html, /Owner review/);
  assert.match(html, /normal_review_path/);
  assert.match(html, /gemini-3\.5-flash-lite/);
  assert.match(html, /Input hash/);
  assert.match(html, /1 recommendation for res-test-1: OWNER_REVIEW\./);
});

test("audit detail handles missing routing, output, and AI metadata clearly", () => {
  const html = renderAuditDetail(
    makeAuditRecord({
      route: null,
      llm: null,
      final_actions: [],
      triggered_rules: [],
      agent_sequence: [],
      agent_outputs: {},
      explanation_summary: "",
      errors: ["agent failed"],
      fallback_status: "AGENT_FAILURE",
      status: "FAILED",
    }),
  );

  assert.match(html, /No recommendation was recorded/);
  assert.match(html, /No explanation summary was recorded/);
  assert.match(html, /No triggered rules were recorded/);
  assert.match(html, /No agent sequence was recorded/);
  assert.match(html, /No agent outputs were recorded/);
  assert.match(html, /No conditional routing information was recorded/);
  assert.match(html, /No AI explanation metadata was recorded/);
  assert.match(html, /Agent failure/);
  assert.match(html, /agent failed/);
});

test("audit trail marks the selected record and shows detail loading before the fetch resolves", () => {
  const props = {
    loading: false,
    error: null,
    onSelect: () => {},
    onRetry: () => {},
  };
  const selected = renderAuditTrail({
    ...props,
    records: [makeAuditRecord()],
    selectedAuditId: "AUD-WF-TEST0001",
  });
  assert.match(selected, /selected-row/);
  assert.match(selected, /aria-pressed="true"/);
  assert.match(selected, /Loading audit record AUD-WF-TEST0001\.\.\./);

  const empty = renderAuditTrail({
    ...props,
    records: [],
    selectedAuditId: null,
  });
  assert.match(empty, /No audit records yet/);
  assert.match(empty, /Select an audit record to see its full detail/);

  const failed = renderAuditTrail({
    ...props,
    records: [],
    error: "API unavailable",
    selectedAuditId: null,
  });
  assert.match(failed, /Cannot load audit records: API unavailable/);
});

test("advanced console shows provider, model, validation, and fallback metadata", () => {
  const html = render(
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
    policy,
  );

  assert.match(html, /Gemini explanation metadata/);
  assert.match(html, /<dd>gemini<\/dd>/);
  assert.match(html, /<dd>gemini-3\.5-flash-lite<\/dd>/);
  assert.match(html, /<dd>AUTH_ERROR<\/dd>/);
  assert.match(html, /<dd>NOT_RUN<\/dd>/);
  assert.match(html, /<dd>FAILED<\/dd>/);
});
