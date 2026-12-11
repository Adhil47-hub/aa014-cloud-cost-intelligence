import type {
  AnomalyRecord,
  AuditRecord,
  CostEvent,
  FinOpsPolicy,
  ScenarioSummary,
  WorkflowContext,
} from "./types";

const BASE = "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });

  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (body.detail) {
        detail =
          typeof body.detail === "string"
            ? body.detail
            : JSON.stringify(body.detail);
      }
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export const api = {
  policy: () => request<FinOpsPolicy>("/policy"),
  anomalies: () => request<AnomalyRecord[]>("/anomalies"),
  scenarios: () => request<ScenarioSummary[]>("/scenarios"),
  runScenario: (scenarioId: string) =>
    request<WorkflowContext>(`/scenarios/${scenarioId}/run`, { method: "POST" }),
  submitWorkflow: (event: CostEvent) =>
    request<WorkflowContext>("/workflows", {
      method: "POST",
      body: JSON.stringify(event),
    }),
  workflows: () => request<WorkflowContext[]>("/workflows"),
  workflow: (workflowId: string) => request<WorkflowContext>(`/workflows/${workflowId}`),
  auditRecords: () => request<AuditRecord[]>("/audit"),
  auditRecord: (auditId: string) => request<AuditRecord>(`/audit/${auditId}`),
};
