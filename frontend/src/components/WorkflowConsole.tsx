import type { FinOpsPolicy, WorkflowContext } from "../types";
import { formatDateTime, formatMoney, formatSignedPercent } from "./ui";

interface AgentInfo {
  name: string;
  responsibility: string;
  reads: string[];
  writes: string[];
}

// Names match the AGENT_NAME constants in backend/app/agents/*.
const AGENTS: AgentInfo[] = [
  {
    name: "Cost Intake Agent",
    responsibility:
      "Validates and normalises the cost event: identifiers, cost period, baseline and numeric fields.",
    reads: ["cost_event"],
    writes: ["validated_event", "validation_result"],
  },
  {
    name: "Variance Agent",
    responsibility:
      "Calculates the absolute and percentage variance and assigns the severity band from the active policy.",
    reads: ["validated_event"],
    writes: ["variance_metrics"],
  },
  {
    name: "Ownership & Tagging Agent",
    responsibility:
      "Checks that the resource has a recorded owner and every required cost-allocation tag.",
    reads: ["validated_event"],
    writes: ["ownership_status"],
  },
  {
    name: "Budget & Change Agent",
    responsibility:
      "Compares current spend with the budget threshold and records the known planned-change context.",
    reads: ["validated_event"],
    writes: ["budget_flags", "change_context"],
  },
  {
    name: "FinOps Decision Agent",
    responsibility:
      "Evaluates every deterministic rule independently and keeps all applicable actions with evidence, priority and score.",
    reads: [
      "validation_result",
      "variance_metrics",
      "ownership_status",
      "budget_flags",
    ],
    writes: ["final_recommendation"],
  },
];

const DECISION_AGENT_NAME = "FinOps Decision Agent";

// One entry per field of WorkflowContext (backend/app/models/workflow_context.py).
const CONTEXT_FIELDS: { field: string; writer: string }[] = [
  { field: "workflow_id", writer: "Context Builder" },
  { field: "scenario_id", writer: "Context Builder" },
  { field: "status", writer: "Orchestrator" },
  { field: "cost_event", writer: "Context Builder" },
  { field: "validated_event", writer: "Cost Intake Agent" },
  { field: "validation_result", writer: "Cost Intake Agent" },
  { field: "variance_metrics", writer: "Variance Agent" },
  { field: "ownership_status", writer: "Ownership & Tagging Agent" },
  { field: "budget_flags", writer: "Budget & Change Agent" },
  { field: "change_context", writer: "Budget & Change Agent" },
  { field: "agent_outputs", writer: "Orchestrator" },
  { field: "final_recommendation", writer: "FinOps Decision Agent" },
  { field: "explanation", writer: "Explanation service" },
  { field: "audit_reference", writer: "Audit service" },
  { field: "errors", writer: "Orchestrator" },
  { field: "submitted_at", writer: "Context Builder" },
  { field: "completed_at", writer: "Orchestrator" },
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

function inputFacts(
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

type FlowState = "done" | "skipped" | "idle";

interface FlowStage {
  title: string;
  detail: string;
  state: FlowState;
}

const FLOW_BADGE: Record<FlowState, { label: string; className: string }> = {
  done: { label: "completed", className: "tag-ok" },
  skipped: { label: "not executed", className: "severity-medium" },
  idle: { label: "waiting", className: "neutral" },
};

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
        detail: "Creates one shared workflow context with a new workflow ID.",
        state: "idle",
      },
      {
        title: "Run-scoped shared workflow context",
        detail: `Holds the input, agent outputs, decision, explanation and audit reference for this run only (${CONTEXT_FIELDS.length} fields, not permanent memory).`,
        state: "idle",
      },
      {
        title: "Domain agents",
        detail:
          "Cost Intake → Variance → Ownership & Tagging → Budget & Change. They run in this order and share the same context.",
        state: "idle",
      },
      {
        title: "Rules, scoring and evidence",
        detail:
          "The FinOps Decision Agent evaluates every rule independently. No rule suppresses another.",
        state: "idle",
      },
      {
        title: "Decision / recommendation",
        detail:
          "The FinOps Decision Agent returns all applicable actions with priority, score and evidence.",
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
  const domainTraces = asArray(workflow.agent_outputs).filter(
    (trace) =>
      typeof trace?.agent === "string" && trace.agent !== DECISION_AGENT_NAME,
  );
  const domainAgentCount = AGENTS.length - 1;
  const allDomainCompleted =
    domainTraces.length === domainAgentCount &&
    domainTraces.every((trace) => trace.status === "COMPLETED");

  const stages: FlowStage[] = [
    {
      title: "Business input",
      detail: `${workflow.scenario_id ?? "Submitted cost event"} · ${workflow.cost_event?.resource_name ?? "unknown resource"} (${workflow.cost_event?.resource_id ?? "no id"})`,
      state: "done",
    },
    {
      title: "Context builder",
      detail: `Workflow ${workflow.workflow_id || "unknown workflow"} created for this run.`,
      state: "done",
    },
    {
      title: "Run-scoped shared workflow context",
      detail: `${populatedContextFields} of ${CONTEXT_FIELDS.length} context fields populated.`,
      state: "done",
    },
    {
      title: "Domain agents",
      detail: allDomainCompleted
        ? `${domainTraces.length} of ${domainAgentCount} domain agents executed in order: ${domainTraces.map((trace) => trace.agent ?? "unknown agent").join(" → ")}.`
        : `${domainTraces.length} of ${domainAgentCount} domain agents executed (${domainTraces.map((trace) => trace.agent ?? "unknown agent").join(", ") || "none"}); workflow status ${workflow.status || "unknown"}.`,
      state: allDomainCompleted ? "done" : "skipped",
    },
  ];

  const ruleEvaluations = asArray(decision?.rule_evaluations);
  const triggeredRules = asArray(decision?.triggered_rules);
  const evidence = asArray(decision?.evidence);
  const actions = asArray(decision?.actions);

  if (decision && ruleEvaluations.length > 0) {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: `${triggeredRules.length} rule(s) triggered · priority ${decision.priority ?? "—"} · score ${decision.score ?? "—"} · ${evidence.length} evidence item(s). Evaluated by the FinOps Decision Agent.`,
      state: "done",
    });
  } else if (decision) {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: `Rules were not evaluated (${decision.decision_status ?? "unknown"}). No recommendation is produced from invalid or incomplete input.`,
      state: "skipped",
    });
  } else {
    stages.push({
      title: "Rules, scoring and evidence",
      detail: "Not run: the FinOps Decision Agent produced no output.",
      state: "skipped",
    });
  }

  stages.push({
    title: "Decision / recommendation",
    detail: decision
      ? actions.length > 0
        ? `${decision.decision_status ?? "UNKNOWN"}: ${actions.join(", ")} from the FinOps Decision Agent.`
        : `${decision.decision_status ?? "UNKNOWN"}: no action returned by the FinOps Decision Agent.`
      : "No decision output was produced.",
    state: decision ? "done" : "skipped",
  });

  stages.push({
    title: "Explanation",
    detail:
      workflow.explanation?.headline ??
      "No explanation headline was recorded for this run.",
    state: workflow.explanation ? "done" : "skipped",
  });

  stages.push({
    title: "Audit",
    detail: workflow.audit_reference
      ? `Audit record ${workflow.audit_reference} stores the input reference, agent sequence, outputs, rules and final actions.`
      : "No audit record was written for this run.",
    state: workflow.audit_reference ? "done" : "skipped",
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
  const traces = new Map(
    asArray(workflow?.agent_outputs)
      .filter((trace) => typeof trace?.agent === "string" && trace.agent !== "")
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

      <h3>Run-scoped shared workflow context</h3>
      <p className="muted small">
        One context object is created per run by the Context Builder. Every
        agent reads from it and writes its structured output back into it. This
        is run-scoped shared workflow context, not permanent memory: the MVP
        keeps it in memory and it is lost when the API restarts.
      </p>
      <div className="table-scroll">
        <table className="data-table context-table">
          <thead>
            <tr>
              <th>Context field</th>
              <th>Written by</th>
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
                <td className="small">{entry.writer}</td>
                <td className="small">{entry.cell.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>Agent execution order and structured outputs</h3>
      <p className="muted small">
        Agents run one after another. Each agent has one responsibility, reads
        the shared context (and the active FinOps policy), and returns a
        structured output.
      </p>
      <ol className="agent-timeline">
        {AGENTS.map((agent) => {
          const trace = traces.get(agent.name);
          const status =
            trace && typeof trace.status === "string" && trace.status
              ? trace.status
              : "UNKNOWN";
          const facts =
            workflow && trace ? inputFacts(agent.name, workflow, policy) : [];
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
              <p className="small muted agent-io">
                Reads from context: {agent.reads.join(", ")} · Writes to
                context: {agent.writes.join(", ")}
              </p>
              {trace ? (
                <>
                  <p className="small muted agent-summary">
                    {trace.summary || "No summary was recorded."}
                  </p>
                  {facts.length > 0 ? (
                    <>
                      <span className="field-label">Input used</span>
                      <ul className="fact-list">
                        {facts.map((fact) => (
                          <li key={fact}>{fact}</li>
                        ))}
                      </ul>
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
    </section>
  );
}
