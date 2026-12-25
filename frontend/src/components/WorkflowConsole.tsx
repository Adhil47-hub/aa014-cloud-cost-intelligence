import type {
  AgentTrace,
  FinOpsPolicy,
  WorkflowContext,
} from "../types";
import { formatDateTime, formatMoney, formatSignedPercent } from "./ui";

interface AgentInfo {
  name: string;
  responsibility: string;
  inputs: string;
  output: string;
}

// Names match the AGENT_NAME constants in backend/app/agents/*.
const AGENTS: AgentInfo[] = [
  {
    name: "Cost Intake Agent",
    responsibility:
      "Validates and normalises the cost event: identifiers, cost period, baseline and numeric fields.",
    inputs:
      "cost_event and the active FinOps policy, passed by the orchestrator.",
    output:
      "returns validated_event and validation_result; the orchestrator records both in the context.",
  },
  {
    name: "Variance Agent",
    responsibility:
      "Calculates the absolute and percentage variance and assigns the severity band from the active policy.",
    inputs:
      "validated_event and the active FinOps policy, passed by the orchestrator.",
    output:
      "returns variance_metrics; the orchestrator records it in the context.",
  },
  {
    name: "Ownership & Tagging Agent",
    responsibility:
      "Checks that the resource has a recorded owner and every required cost-allocation tag.",
    inputs:
      "validated_event and the active FinOps policy, passed by the orchestrator.",
    output:
      "returns ownership_status; the orchestrator records it in the context.",
  },
  {
    name: "Budget & Change Agent",
    responsibility:
      "Compares current spend with the budget threshold and produces the known planned-change context.",
    inputs:
      "validated_event and the active FinOps policy, passed by the orchestrator.",
    output:
      "returns budget_flags and change_context; the orchestrator records both in the context.",
  },
  {
    name: "FinOps Decision Agent",
    responsibility:
      "Evaluates every deterministic rule independently and keeps all applicable actions with evidence, priority and score.",
    inputs:
      "the WorkflowContext directly, plus the active FinOps policy. It evaluates the available agent outputs in the context.",
    output:
      "returns final_recommendation; the orchestrator records it in the context.",
  },
];

const DECISION_AGENT_NAME = "FinOps Decision Agent";

// Base score by variance severity (backend PRIORITY_SCORE_BASE), plus 10 per
// extra action beyond the first, capped at 100.
const SCORE_BASE: Record<string, number> = { LOW: 15, MEDIUM: 45, HIGH: 75 };

// The four domain agents. The FinOps Decision Agent is not counted in the
// Domain Agents stage status.
const DOMAIN_AGENT_NAMES: string[] = AGENTS.filter(
  (agent) => agent.name !== DECISION_AGENT_NAME,
).map((agent) => agent.name);

// One entry per field of WorkflowContext (backend/app/models/workflow_context.py).
// The producer creates the value; the recorder stores it in the context.
const CONTEXT_FIELDS: {
  field: string;
  producer: string;
  recorder: string;
}[] = [
  { field: "workflow_id", producer: "Context Builder", recorder: "Context Builder" },
  { field: "scenario_id", producer: "Context Builder", recorder: "Context Builder" },
  { field: "status", producer: "Orchestrator", recorder: "Orchestrator" },
  { field: "cost_event", producer: "Business input", recorder: "Context Builder" },
  { field: "validated_event", producer: "Cost Intake Agent", recorder: "Orchestrator" },
  { field: "validation_result", producer: "Cost Intake Agent", recorder: "Orchestrator" },
  { field: "variance_metrics", producer: "Variance Agent", recorder: "Orchestrator" },
  {
    field: "ownership_status",
    producer: "Ownership & Tagging Agent",
    recorder: "Orchestrator",
  },
  { field: "budget_flags", producer: "Budget & Change Agent", recorder: "Orchestrator" },
  { field: "change_context", producer: "Budget & Change Agent", recorder: "Orchestrator" },
  {
    field: "agent_outputs",
    producer: "Orchestrator (execution trace)",
    recorder: "Orchestrator",
  },
  {
    field: "final_recommendation",
    producer: "FinOps Decision Agent",
    recorder: "Orchestrator",
  },
  { field: "explanation", producer: "Explanation service", recorder: "Orchestrator" },
  { field: "audit_reference", producer: "Audit service", recorder: "Orchestrator" },
  { field: "errors", producer: "Orchestrator", recorder: "Orchestrator" },
  { field: "submitted_at", producer: "Context Builder", recorder: "Context Builder" },
  { field: "completed_at", producer: "Orchestrator", recorder: "Orchestrator" },
];

interface ContextCell {
  state: "set" | "empty";
  value: string;
}

function setValue(value: string): ContextCell {
  return { state: "set", value };
}

function emptyValue(value: string): ContextCell {
  return { state: "empty", value };
}

function asArray<T>(value: T[] | null | undefined): T[] {
  return Array.isArray(value) ? value : [];
}

function safeMoney(value: unknown, currency: string): string {
  return typeof value === "number" && Number.isFinite(value)
    ? formatMoney(value, currency)
    : "—";
}

function safePercent(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? formatSignedPercent(value)
    : "—";
}

function safeDateTime(value: unknown): string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value))
    ? formatDateTime(value)
    : "—";
}

function contextCell(field: string, workflow: WorkflowContext): ContextCell {
  const costEvent = workflow.cost_event;
  const currency = costEvent?.currency ?? "";
  switch (field) {
    case "workflow_id":
      return setValue(workflow.workflow_id || "not set");
    case "scenario_id":
      return workflow.scenario_id
        ? setValue(workflow.scenario_id)
        : emptyValue("not a seeded scenario");
    case "status":
      return setValue(workflow.status || "unknown");
    case "cost_event": {
      if (!costEvent) {
        return emptyValue("not set");
      }
      return setValue(
        `${costEvent.resource_name ?? "unknown resource"} (${costEvent.resource_id ?? "no id"}) · ${costEvent.cost_period_start ?? "—"} to ${costEvent.cost_period_end ?? "—"}`,
      );
    }
    case "validated_event":
      return workflow.validated_event
        ? setValue("normalised copy of the cost event")
        : emptyValue("not set");
    case "validation_result": {
      const validation = workflow.validation_result;
      if (!validation) {
        return emptyValue("not set");
      }
      return setValue(
        validation.is_valid
          ? `valid · ${validation.period_days ?? "—"}-day cost period`
          : `rejected · ${asArray(validation.errors).length} validation error(s)`,
      );
    }
    case "variance_metrics": {
      const variance = workflow.variance_metrics;
      return variance
        ? setValue(
            `${variance.direction ?? "UNKNOWN"} ${safePercent(variance.percentage_variance)} · severity ${variance.severity ?? "UNKNOWN"}`,
          )
        : emptyValue("not set");
    }
    case "ownership_status": {
      const ownership = workflow.ownership_status;
      if (!ownership) {
        return emptyValue("not set");
      }
      return setValue(
        ownership.is_compliant
          ? "owner found · all required tags present"
          : `gaps: ${asArray(ownership.missing_metadata).join(", ") || "unknown"}`,
      );
    }
    case "budget_flags": {
      const budget = workflow.budget_flags;
      if (!budget) {
        return emptyValue("not set");
      }
      const utilisation =
        typeof budget.budget_utilisation_percent === "number" &&
        Number.isFinite(budget.budget_utilisation_percent)
          ? `${budget.budget_utilisation_percent.toFixed(2)}% utilisation`
          : "utilisation not set";
      return setValue(
        `${budget.budget_breached ? `breached by ${safeMoney(budget.budget_excess, currency)}` : "within budget"} · ${utilisation}`,
      );
    }
    case "change_context": {
      const count = Object.keys(workflow.change_context ?? {}).length;
      return count > 0
        ? setValue(`${count} fields recorded`)
        : emptyValue("not set");
    }
    case "agent_outputs": {
      const outputs = asArray(workflow.agent_outputs).filter(
        (trace) => trace?.agent !== undefined,
      );
      return outputs.length > 0
        ? setValue(
            `${outputs.length} trace(s): ${outputs.map((trace) => trace.agent ?? "unknown agent").join(" → ")}`,
          )
        : emptyValue("not started");
    }
    case "final_recommendation": {
      const decision = workflow.final_recommendation;
      if (!decision) {
        return emptyValue("not set");
      }
      const actions = asArray(decision.actions);
      return setValue(
        `${actions.join(", ") || "no action"} · ${decision.decision_status ?? "unknown"} · priority ${decision.priority ?? "—"} · score ${decision.score ?? "—"}`,
      );
    }
    case "explanation":
      return workflow.explanation?.headline
        ? setValue(workflow.explanation.headline)
        : emptyValue("not set");
    case "audit_reference":
      return workflow.audit_reference
        ? setValue(workflow.audit_reference)
        : emptyValue("not recorded");
    case "errors": {
      const errors = asArray(workflow.errors);
      return errors.length > 0
        ? setValue(
            `${errors.length} error(s): ${errors.join(" | ")}`,
          )
        : emptyValue("none");
    }
    case "submitted_at":
      return setValue(safeDateTime(workflow.submitted_at));
    case "completed_at":
      return workflow.completed_at
        ? setValue(safeDateTime(workflow.completed_at))
        : emptyValue("not set");
    default:
      return emptyValue("—");
  }
}

// Reconstructs contextual details from the final workflow context. These are
// not a record of the exact input received by the agent at execution time.
function reconstructedInputFacts(
  agentName: string,
  workflow: WorkflowContext,
  policy: FinOpsPolicy | null,
): string[] {
  const event = workflow.validated_event ?? workflow.cost_event;
  const currency = workflow.cost_event?.currency ?? "";
  if (!event) {
    return ["No cost event is available in the workflow context."];
  }
  switch (agentName) {
    case "Cost Intake Agent": {
      const input = workflow.cost_event;
      if (!input) {
        return ["cost_event is missing from the workflow context."];
      }
      return [
        `cost_event.resource_id: ${input.resource_id ?? "missing"} (${input.resource_type ?? "unknown type"})`,
        `cost_event period: ${input.cost_period_start ?? "—"} to ${input.cost_period_end ?? "—"}`,
        `cost_event.baseline_cost: ${safeMoney(input.baseline_cost, currency)}`,
        `cost_event.current_cost: ${safeMoney(input.current_cost, currency)}`,
        `cost_event.budget_threshold: ${safeMoney(input.budget_threshold, currency)}`,
        `cost_event.planned_change: ${input.planned_change ? "yes" : "no"}${
          input.change_reference ? ` (${input.change_reference})` : ""
        }`,
        `cost_event.owner: ${input.owner ?? "missing"}; tags present: ${Object.keys(input.tags ?? {}).length}`,
      ];
    }
    case "Variance Agent": {
      const bands = workflow.variance_metrics?.thresholds;
      const medium =
        bands?.medium_variance_percent ?? policy?.medium_variance_percent;
      const high = bands?.high_variance_percent ?? policy?.high_variance_percent;
      return [
        `validated_event.baseline_cost: ${safeMoney(event.baseline_cost, currency)}`,
        `validated_event.current_cost: ${safeMoney(event.current_cost, currency)}`,
        `policy bands: MEDIUM ≥ ${medium ?? "—"}%, HIGH ≥ ${high ?? "—"}%`,
      ];
    }
    case "Ownership & Tagging Agent": {
      const required =
        workflow.ownership_status?.required_tags ?? policy?.required_tags ?? [];
      const tags = Object.entries(event.tags ?? {});
      return [
        `validated_event.owner: ${event.owner ?? "missing"}`,
        `validated_event.tags: ${
          tags.length === 0
            ? "none"
            : tags.map(([key, value]) => `${key}=${value}`).join(", ")
        }`,
        `policy required_tags: ${asArray(required).join(", ") || "none"}`,
      ];
    }
    case "Budget & Change Agent":
      return [
        `validated_event.current_cost: ${safeMoney(event.current_cost, currency)}`,
        `validated_event.budget_threshold: ${safeMoney(event.budget_threshold, currency)}`,
        `validated_event.planned_change: ${event.planned_change ? "yes" : "no"}; change_reference: ${event.change_reference ?? "none"}`,
      ];
    case "FinOps Decision Agent": {
      const validation = workflow.validation_result;
      const variance = workflow.variance_metrics;
      const ownership = workflow.ownership_status;
      const budget = workflow.budget_flags;
      const facts: string[] = [
        `validation_result: ${
          validation ? (validation.is_valid ? "valid" : "rejected") : "missing"
        }`,
      ];
      if (variance) {
        facts.push(
          `variance_metrics: ${variance.direction ?? "UNKNOWN"} ${safePercent(variance.percentage_variance)} · ${variance.severity ?? "UNKNOWN"}`,
        );
      }
      if (ownership) {
        facts.push(
          `ownership_status: ${
            ownership.is_compliant
              ? "compliant"
              : `gaps (${asArray(ownership.missing_metadata).join(", ") || "unknown"})`
          }`,
        );
      }
      if (budget) {
        facts.push(
          `budget_flags: ${
            budget.budget_breached
              ? `breached by ${safeMoney(budget.budget_excess, currency)}`
              : "within budget"
          }; planned change: ${budget.planned_change ? "yes" : "no"}`,
        );
      }
      return facts;
    }
    default:
      return [];
  }
}

type FlowState =
  | "completed"
  | "partially_completed"
  | "failed"
  | "not_executed"
  | "idle";

interface FlowStage {
  title: string;
  detail: string;
  state: FlowState;
}

const FLOW_BADGE: Record<FlowState, { label: string; className: string }> = {
  completed: { label: "COMPLETED", className: "tag-ok" },
  partially_completed: {
    label: "PARTIALLY COMPLETED",
    className: "severity-medium",
  },
  failed: { label: "FAILED", className: "trace-failed" },
  not_executed: { label: "NOT EXECUTED", className: "trace-skipped" },
  idle: { label: "IDLE", className: "neutral" },
};

function isValidTrace(trace: AgentTrace | null | undefined): trace is AgentTrace {
  return (
    typeof trace?.agent === "string" &&
    trace.agent !== "" &&
    typeof trace.status === "string"
  );
}

function domainStageState(
  workflow: WorkflowContext,
  domainTraces: AgentTrace[],
): FlowState {
  const completed = domainTraces.filter(
    (trace) => trace.status === "COMPLETED",
  ).length;
  const failed = domainTraces.filter(
    (trace) => trace.status === "FAILED",
  ).length;

  // A failed intake with no completed domain agent is a total failure, even
  // when the workflow status is INVALID_INPUT.
  if (failed > 0 && completed === 0) {
    return "failed";
  }
  if (
    workflow.status === "INVALID_INPUT" ||
    workflow.validation_result?.is_valid === false
  ) {
    return "not_executed";
  }
  if (completed === DOMAIN_AGENT_NAMES.length && failed === 0) {
    return "completed";
  }
  if (completed > 0) {
    return "partially_completed";
  }
  if (failed > 0) {
    return "failed";
  }
  return "not_executed";
}

function buildFlow(
  workflow: WorkflowContext | null,
  populatedContextFields: number,
): FlowStage[] {
  if (!workflow) {
    return [
      {
        title: "Business input",
        detail:
          "Select a seeded anomaly and press “Run anomaly review”, or submit a cost event below.",
        state: "idle",
      },
      {
        title: "Context builder",
        detail:
          "The Context Builder initializes one run-scoped shared workflow context with a new workflow ID.",
        state: "idle",
      },
      {
        title: "Run-scoped shared workflow context",
        detail: `Holds the input, agent outputs, decision, explanation and audit reference for this run only (${CONTEXT_FIELDS.length} fields, not permanent memory). The orchestrator records the agent outputs in it.`,
        state: "idle",
      },
      {
        title: "Domain agents",
        detail:
          "Cost Intake → Variance → Ownership & Tagging → Budget & Change. The orchestrator runs them in this order, passes the required inputs and policy, and records their outputs in the context.",
        state: "idle",
      },
      {
        title: "Rules, scoring and evidence",
        detail:
          "The FinOps Decision Agent receives the WorkflowContext directly and evaluates every rule independently. No rule suppresses another.",
        state: "idle",
      },
      {
        title: "Decision / recommendation",
        detail:
          "The FinOps Decision Agent returns all applicable actions with priority, score and evidence.",
        state: "idle",
      },
      {
        title: "LLM explanation enhancement",
        detail:
          "Optional controlled LLM summary of the deterministic findings. Output is validated. Any failure uses the deterministic explanation.",
        state: "idle",
      },
      {
        title: "Explanation",
        detail:
          "Built from the workflow context only. It never adds evidence that the agents did not produce.",
        state: "idle",
      },
      {
        title: "Audit",
        detail:
          "An in-memory audit record stores the input, agent sequence, outputs, rules and final actions.",
        state: "idle",
      },
    ];
  }

  const decision = workflow.final_recommendation;
  const traces = asArray<AgentTrace | null | undefined>(workflow.agent_outputs);
  const domainTraces = traces.filter(
    (trace): trace is AgentTrace =>
      isValidTrace(trace) && DOMAIN_AGENT_NAMES.includes(trace.agent),
  );
  const decisionTrace = traces.find(
    (trace) => trace?.agent === DECISION_AGENT_NAME,
  );
  const decisionFailed = decisionTrace?.status === "FAILED";

  const completedDomain = domainTraces.filter(
    (trace) => trace.status === "COMPLETED",
  ).length;
  const failedDomain = domainTraces.filter(
    (trace) => trace.status === "FAILED",
  ).length;
  const domainState = domainStageState(workflow, domainTraces);
  const recordedOrder = domainTraces
    .map((trace) => `${trace.agent} (${trace.status})`)
    .join(" → ");
  const agentNames = domainTraces
    .map((trace) => trace.agent)
    .join(" → ");

  let domainDetail: string;
  switch (domainState) {
    case "completed":
      domainDetail = `${completedDomain} of ${DOMAIN_AGENT_NAMES.length} domain agents completed in order: ${agentNames}.`;
      break;
    case "partially_completed":
      domainDetail = `${completedDomain} of ${DOMAIN_AGENT_NAMES.length} domain agents completed and ${failedDomain} failed. Run order: ${recordedOrder}. Workflow status: ${workflow.status || "unknown"}.`;
      break;
    case "failed":
      domainDetail = `No domain agent completed; ${failedDomain} failed. Run order: ${recordedOrder}. Workflow status: ${workflow.status || "unknown"}.`;
      break;
    default:
      domainDetail =
        workflow.status === "INVALID_INPUT" ||
        workflow.validation_result?.is_valid === false
          ? "Input validation failed, so domain-agent analysis did not run. Workflow status: INVALID_INPUT."
          : "No domain agent trace is recorded for this run.";
  }

  const stages: FlowStage[] = [
    {
      title: "Business input",
      detail: `${workflow.scenario_id ?? "Submitted cost event"} · ${workflow.cost_event?.resource_name ?? "unknown resource"} (${workflow.cost_event?.resource_id ?? "no id"})`,
      state: "completed",
    },
    {
      title: "Context builder",
      detail: `The Context Builder initialized workflow ${workflow.workflow_id || "unknown workflow"} for this run.`,
      state: "completed",
    },
    {
      title: "Run-scoped shared workflow context",
      detail: `${populatedContextFields} of ${CONTEXT_FIELDS.length} context fields populated. The orchestrator records the agent outputs, decision, explanation and audit reference in the context.`,
      state: "completed",
    },
    {
      title: "Domain agents",
      detail: domainDetail,
      state: domainState,
    },
  ];

  const ruleEvaluations = asArray(decision?.rule_evaluations);
  const triggeredRules = asArray(decision?.triggered_rules);
  const evidence = asArray(decision?.evidence);
  const actions = asArray(decision?.actions);

  if (decisionFailed) {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: "The FinOps Decision Agent failed; rules were not evaluated.",
      state: "failed",
    });
  } else if (decision && ruleEvaluations.length > 0) {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: `${triggeredRules.length} rule(s) triggered · priority ${decision.priority ?? "—"} · score ${decision.score ?? "—"} · ${evidence.length} evidence item(s). Evaluated by the FinOps Decision Agent.`,
      state: "completed",
    });
  } else if (decision) {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: `Rules were not evaluated (${decision.decision_status ?? "unknown"}). No recommendation is produced from invalid or incomplete input.`,
      state: "not_executed",
    });
  } else {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: "Not run: the FinOps Decision Agent produced no output.",
      state: "not_executed",
    });
  }

  stages.push({
    title: "Decision / recommendation",
    detail: decisionFailed
      ? "The FinOps Decision Agent failed and produced no decision output."
      : decision
        ? actions.length > 0
          ? `${decision.decision_status ?? "UNKNOWN"}: ${actions.join(", ")} from the FinOps Decision Agent.`
          : `${decision.decision_status ?? "UNKNOWN"}: no action returned by the FinOps Decision Agent.`
        : "No decision output was produced.",
    state: decisionFailed
      ? "failed"
      : decision && decision.decision_status === "RECOMMENDED"
        ? "completed"
        : "not_executed",
  });

  const llm = workflow.explanation?.llm ?? null;
  if (!llm) {
    stages.push({
      title: "LLM explanation enhancement",
      detail:
        "No LLM enhancement metadata was recorded for this run. The deterministic explanation is shown.",
      state: "not_executed",
    });
  } else if (llm.status === "SUCCESS") {
    const content = llm.content;
    const hasValidContent =
      content !== null &&
      content !== undefined &&
      typeof content.summary === "string" &&
      content.summary.trim().length > 0 &&
      typeof content.investigation_summary === "string" &&
      content.investigation_summary.trim().length > 0 &&
      Array.isArray(content.reasons) &&
      content.reasons.length > 0 &&
      content.reasons.every(
        (reason) => typeof reason === "string" && reason.trim().length > 0,
      );
    if (!hasValidContent) {
      stages.push({
        title: "LLM explanation enhancement",
        detail:
          "LLM status is SUCCESS but valid enhanced content is missing. The deterministic explanation is preserved.",
        state: "failed",
      });
    } else {
      const duration =
        typeof llm.duration_ms === "number" && Number.isFinite(llm.duration_ms)
          ? llm.duration_ms.toFixed(2)
          : "0.00";
      stages.push({
        title: "LLM explanation enhancement",
        detail: `LLM-enhanced explanation from ${llm.provider} (${llm.model}) in ${duration} ms. Output validation passed. The deterministic fields are unchanged.`,
        state: "completed",
      });
    }
  } else if (llm.status === "DISABLED") {
    stages.push({
      title: "LLM explanation enhancement",
      detail:
        "LLM disabled. The deterministic explanation is used and no provider call is made.",
      state: "not_executed",
    });
  } else if (llm.status === "SKIPPED") {
    stages.push({
      title: "LLM explanation enhancement",
      detail:
        "LLM enhancement skipped for this workflow because no valid recommendation was produced. The deterministic explanation is used and no provider call is made.",
      state: "not_executed",
    });
  } else {
    const category = llm.error_category ? ` (${llm.error_category})` : "";
    stages.push({
      title: "LLM explanation enhancement",
      detail: `Deterministic fallback used: LLM status ${llm.status}${category}. The deterministic explanation is preserved.`,
      state: "failed",
    });
  }

  stages.push({
    title: "Explanation",
    detail:
      workflow.explanation?.headline ??
      "No explanation headline was recorded for this run.",
    state: workflow.explanation ? "completed" : "not_executed",
  });

  stages.push({
    title: "Audit",
    detail: workflow.audit_reference
      ? `Audit record ${workflow.audit_reference} stores the input reference, agent sequence, outputs, rules and final actions.`
      : "No audit record was written for this run.",
    state: workflow.audit_reference ? "completed" : "not_executed",
  });

  return stages;
}

interface Props {
  workflow: WorkflowContext | null;
  policy: FinOpsPolicy | null;
}

export function WorkflowConsole({ workflow, policy }: Props) {
  const cells = CONTEXT_FIELDS.map((entry) => ({
    ...entry,
    cell: workflow
      ? contextCell(entry.field, workflow)
      : emptyValue("not started"),
  }));
  const populated = cells.filter((entry) => entry.cell.state === "set").length;
  const stages = buildFlow(workflow, populated);
  const decision = workflow?.final_recommendation ?? null;
  const llmMetadata = workflow?.explanation?.llm ?? null;
  const traces = new Map(
    asArray<AgentTrace | null | undefined>(workflow?.agent_outputs)
      .filter(
        (trace): trace is AgentTrace =>
          isValidTrace(trace) && trace.agent !== "",
      )
      .map((trace) => [trace.agent, trace] as const),
  );

  return (
    <section className="card workflow-console">
      <div className="card-header">
        <div>
          <h2>Workflow console</h2>
          <p className="muted small">
            How this application turns a cost event into a recommendation:
            business input, run-scoped shared workflow context, five agents,
            deterministic rules, explanation and audit.{" "}
            {workflow
              ? `Current run: ${workflow.workflow_id || "unknown workflow"}.`
              : "Run a scenario or submit a cost event to fill the console with real outputs."}
          </p>
        </div>
        {workflow ? (
          <span className="badge neutral">{workflow.status || "UNKNOWN"}</span>
        ) : null}
      </div>

      <h3>Execution flow</h3>
      <ol className="flow">
        {stages.map((stage, index) => (
          <li key={stage.title} className={`flow-step ${stage.state}`}>
            <span className="flow-marker">{index + 1}</span>
            <div className="flow-body">
              <div className="flow-title-row">
                <strong>{stage.title}</strong>
                <span
                  className={`badge ${FLOW_BADGE[stage.state].className}`}
                >
                  {FLOW_BADGE[stage.state].label}
                </span>
              </div>
              <p className="small muted flow-detail">{stage.detail}</p>
            </div>
          </li>
        ))}
      </ol>

      <details className="console-group" open>
        <summary>Run-scoped shared workflow context</summary>
      <p className="muted small">
        The Context Builder initializes one run-scoped shared workflow context
        for each run. The orchestrator passes the required inputs and the
        active FinOps policy to each domain agent. Domain agents return
        structured outputs, and the orchestrator records those outputs in the
        context. The FinOps Decision Agent receives the WorkflowContext
        directly and evaluates the available agent outputs. This is run-scoped
        shared workflow context, not permanent memory: the MVP keeps it in
        memory and it is lost when the API restarts.
      </p>
      <div className="table-scroll">
        <table className="data-table context-table">
          <thead>
            <tr>
              <th>Context field</th>
              <th>Produced by</th>
              <th>Recorded by</th>
              <th>Value in this run</th>
            </tr>
          </thead>
          <tbody>
            {cells.map((entry) => (
              <tr
                key={entry.field}
                className={entry.cell.state === "empty" ? "context-empty" : ""}
              >
                <td>
                  <code>{entry.field}</code>
                </td>
                <td className="small">{entry.producer}</td>
                <td className="small">{entry.recorder}</td>
                <td className="small">{entry.cell.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </details>

      <details className="console-group" open>
        <summary>Agent execution order and structured outputs</summary>
      <p className="muted small">
        Agents run one after another in the order shown. The orchestrator
        passes the required inputs and the active FinOps policy to each domain
        agent. Each domain agent returns a structured output, and the
        orchestrator records it in the run-scoped shared workflow context. The
        FinOps Decision Agent receives the WorkflowContext directly.
      </p>
      <ol className="agent-timeline">
        {AGENTS.map((agent) => {
          const trace = traces.get(agent.name);
          const status =
            trace && typeof trace.status === "string" && trace.status
              ? trace.status
              : "UNKNOWN";
          const facts =
            workflow && trace
              ? reconstructedInputFacts(agent.name, workflow, policy)
              : [];
          return (
            <li key={agent.name} className="agent-step">
              <div className="agent-head">
                <span className="trace-step">{trace ? (trace.step ?? "–") : "–"}</span>
                <strong>{agent.name}</strong>
                {trace ? (
                  <span className={`badge trace-${status.toLowerCase()}`}>
                    {status}
                  </span>
                ) : (
                  <span className="badge trace-skipped">NOT EXECUTED</span>
                )}
                {trace &&
                typeof trace.duration_ms === "number" &&
                Number.isFinite(trace.duration_ms) ? (
                  <span className="muted small">
                    {trace.duration_ms.toFixed(2)} ms
                  </span>
                ) : null}
              </div>
              <p className="small agent-responsibility">{agent.responsibility}</p>
              <p className="small muted agent-io">Input: {agent.inputs}</p>
              <p className="small muted agent-io">Output: {agent.output}</p>
              {trace ? (
                <>
                  <p className="small muted agent-summary">
                    {trace.summary || "No summary was recorded."}
                  </p>
                  {facts.length > 0 ? (
                    <>
                      <span className="field-label">
                        Relevant input reconstructed from workflow context
                      </span>
                      <ul className="fact-list">
                        {facts.map((fact) => (
                          <li key={fact}>{fact}</li>
                        ))}
                      </ul>
                      <p className="small muted">
                        Contextual details reconstructed from the workflow state
                        after the run. They are not a record of the exact input
                        received at execution time.
                      </p>
                    </>
                  ) : null}
                  {trace.output ? (
                    <details className="agent-output">
                      <summary>Structured output (JSON)</summary>
                      <pre className="json-output">
                        {JSON.stringify(trace.output, null, 2)}
                      </pre>
                    </details>
                  ) : (
                    <p className="small muted">
                      No structured output was recorded.
                    </p>
                  )}
                </>
              ) : (
                <p className="small muted">
                  {workflow
                    ? "Not executed for this run. The workflow stopped before this agent."
                    : "Not run yet. Run a scenario or submit a cost event to execute this agent."}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      </details>

      <details className="console-group" open>
        <summary>Raw rule evaluations and score</summary>
      {workflow && decision ? (
        <>
          <p className="muted small">
            Every deterministic rule is evaluated independently; no rule
            suppresses another. Priority is High when BUDGET_ESCALATION or
            INVESTIGATE_SPIKE is present, Medium when TAGGING_FIX or
            OWNER_REVIEW is present, and Low otherwise. Priority {""}
            {decision.priority ?? "—"} · score {decision.score ?? "—"} ·{" "}
            {asArray(decision.triggered_rules).join(", ") || "no triggered rules"}.
          </p>
          {workflow.variance_metrics &&
          decision.decision_status === "RECOMMENDED" ? (
            <p className="muted small score-hint">
              Score {decision.score} = base{" "}
              {SCORE_BASE[workflow.variance_metrics.severity] ?? "—"} for{" "}
              {workflow.variance_metrics.severity} variance size + 10 per extra
              action beyond the first, capped at 100.
            </p>
          ) : null}
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Rule</th>
                  <th>Action</th>
                  <th>Result</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {asArray(decision.rule_evaluations).map((rule) => (
                  <tr key={rule.rule_id}>
                    <td>
                      <code>{rule.rule_id}</code>
                      <div className="muted small">{rule.description}</div>
                    </td>
                    <td>{rule.action}</td>
                    <td>
                      <span
                        className={
                          rule.triggered ? "badge tag-missing" : "badge neutral"
                        }
                      >
                        {rule.triggered ? "triggered" : "not triggered"}
                      </span>
                    </td>
                    <td className="muted small">{rule.reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {asArray(decision.rule_evaluations).length === 0 ? (
            <p className="muted small">No rule evaluations are recorded.</p>
          ) : null}
        </>
      ) : (
        <p className="muted small">
          No decision output is recorded for this run, so raw rules and score
          are not available.
        </p>
      )}
      </details>

      <details className="console-group" open>
        <summary>Gemini explanation metadata</summary>
      {llmMetadata ? (
        <dl className="definition-list">
          <div>
            <dt>Provider</dt>
            <dd>{llmMetadata.provider}</dd>
          </div>
          <div>
            <dt>Model</dt>
            <dd>{llmMetadata.model}</dd>
          </div>
          <div>
            <dt>Status</dt>
            <dd>{llmMetadata.status}</dd>
          </div>
          <div>
            <dt>Fallback used</dt>
            <dd>{String(llmMetadata.fallback_used)}</dd>
          </div>
          <div>
            <dt>Validation status</dt>
            <dd>{llmMetadata.validation_status}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>
              {typeof llmMetadata.duration_ms === "number" &&
              Number.isFinite(llmMetadata.duration_ms)
                ? `${llmMetadata.duration_ms.toFixed(2)} ms`
                : "—"}
            </dd>
          </div>
          <div>
            <dt>Error category</dt>
            <dd>{llmMetadata.error_category ?? "none"}</dd>
          </div>
        </dl>
      ) : (
        <p className="muted small">
          No Gemini explanation metadata is recorded for this run.
        </p>
      )}
      </details>
    </section>
  );
}
