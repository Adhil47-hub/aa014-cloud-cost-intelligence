export type ActionType =
  | "NO_ACTION"
  | "OWNER_REVIEW"
  | "INVESTIGATE_SPIKE"
  | "TAGGING_FIX"
  | "BUDGET_ESCALATION";

export type Severity = "LOW" | "MEDIUM" | "HIGH";

export type WorkflowStatus = "PENDING" | "COMPLETED" | "INVALID_INPUT" | "FAILED";

export interface CostEvent {
  resource_id: string;
  resource_name: string;
  resource_type: string;
  subscription_id: string | null;
  currency: string;
  cost_period_start: string;
  cost_period_end: string;
  baseline_cost: number;
  current_cost: number;
  budget_threshold: number;
  owner: string | null;
  tags: Record<string, string>;
  planned_change: boolean;
  change_reference: string | null;
  change_note: string | null;
}

export interface MonthlySpend {
  month: string;
  cost: number;
}

export interface AnomalyRecord {
  resource_id: string;
  resource_name: string;
  resource_type: string;
  scenario_id: string | null;
  description: string;
  history: MonthlySpend[];
  event: CostEvent;
  expected_actions: ActionType[];
}

export interface ScenarioSummary {
  scenario_id: string;
  name: string;
  description: string;
  expected_actions: ActionType[];
  event: CostEvent;
}

export interface ValidationOutput {
  is_valid: boolean;
  errors: string[];
  warnings: string[];
  checked_fields: string[];
  period_days: number | null;
}

export interface VarianceOutput {
  baseline_cost: number;
  current_cost: number;
  absolute_variance: number;
  percentage_variance: number;
  direction: "INCREASE" | "DECREASE" | "FLAT";
  severity: Severity;
  thresholds: Record<string, number>;
}

export interface OwnershipOutput {
  owner: string | null;
  owner_found: boolean;
  required_tags: string[];
  missing_tags: string[];
  required_tags_present: boolean;
  is_compliant: boolean;
  missing_metadata: string[];
}

export interface BudgetChangeOutput {
  budget_threshold: number;
  current_cost: number;
  budget_breached: boolean;
  budget_excess: number;
  budget_utilisation_percent: number;
  planned_change: boolean;
  change_reference: string | null;
  change_note: string | null;
  change_status: "APPROVED_CHANGE_RECORDED" | "NO_CHANGE_RECORDED";
}

export interface RuleEvaluation {
  rule_id: string;
  description: string;
  triggered: boolean;
  action: ActionType;
  reason: string;
}

export interface EvidenceItem {
  source_agent: string;
  metric: string;
  value: string;
  detail: string;
}

export interface DecisionOutput {
  decision_status: "RECOMMENDED" | "INVALID_INPUT" | "INCOMPLETE";
  is_actionable: boolean;
  actions: ActionType[];
  triggered_rules: string[];
  reasons: string[];
  evidence: EvidenceItem[];
  rule_evaluations: RuleEvaluation[];
  priority: Severity;
  score: number;
  guardrails: string[];
  automated_shutdown: boolean;
}

export type LLMStatus =
  | "SUCCESS"
  | "DISABLED"
  | "SKIPPED"
  | "UNAVAILABLE"
  | "FAILED"
  | "INVALID_OUTPUT";

export type LLMValidationStatus = "PASSED" | "FAILED" | "NOT_RUN";

export interface LLMExplanationContent {
  summary: string;
  reasons: string[];
  investigation_summary: string;
}

export interface LLMExecutionMetadata {
  llm_used: boolean;
  provider: string;
  model: string;
  status: LLMStatus;
  fallback_used: boolean;
  validation_status: LLMValidationStatus;
  duration_ms: number;
  error_category: string | null;
}

export interface LLMEnhancement extends LLMExecutionMetadata {
  content: LLMExplanationContent | null;
}

export interface Explanation {
  headline: string;
  narrative: string[];
  rule_reasons: string[];
  evidence: EvidenceItem[];
  limitations: string[];
  guardrails: string[];
  llm?: LLMEnhancement | null;
}

export interface AgentTrace {
  step: number;
  agent: string;
  status: "COMPLETED" | "SKIPPED" | "FAILED";
  summary: string;
  output: Record<string, unknown> | null;
  started_at: string;
  duration_ms: number;
}

export interface WorkflowContext {
  workflow_id: string;
  scenario_id: string | null;
  status: WorkflowStatus;
  cost_event: CostEvent;
  validated_event: CostEvent | null;
  validation_result: ValidationOutput | null;
  variance_metrics: VarianceOutput | null;
  ownership_status: OwnershipOutput | null;
  budget_flags: BudgetChangeOutput | null;
  change_context: Record<string, unknown>;
  agent_outputs: AgentTrace[];
  final_recommendation: DecisionOutput | null;
  explanation: Explanation | null;
  audit_reference: string | null;
  errors: string[];
  submitted_at: string;
  completed_at: string | null;
}

export interface WorkflowSummary {
  workflow_id: string;
  scenario_id: string | null;
  resource_id: string;
  resource_name: string;
  status: WorkflowStatus;
  decision_status: string | null;
  actions: ActionType[];
  priority: Severity | null;
  triggered_rules: string[];
  submitted_at: string;
  completed_at: string | null;
  audit_reference: string | null;
}

export interface AuditRecord {
  audit_id: string;
  workflow_id: string;
  scenario_id: string | null;
  executed_at: string;
  input_reference: { cost_event: CostEvent };
  input_hash: string;
  policy: Record<string, unknown>;
  agent_sequence: string[];
  agent_outputs: Record<string, unknown>;
  triggered_rules: string[];
  final_actions: string[];
  explanation_summary: string;
  errors: string[];
  fallback_status: string;
  status: string;
  route?: {
    condition: string;
    route: string;
    destination: string;
    reason: string;
  } | null;
  llm?: LLMExecutionMetadata | null;
}

export interface FinOpsPolicy {
  required_tags: string[];
  medium_variance_percent: number;
  high_variance_percent: number;
  max_period_days: number;
  allow_automated_resource_shutdown: boolean;
}
