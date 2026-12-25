import type {
  FinOpsPolicy,
  LLMEnhancement,
  LLMExplanationContent,
  Severity,
  WorkflowContext,
} from "../types";
import { BudgetPanel } from "./BudgetPanel";
import { OwnershipPanel } from "./OwnershipPanel";
import {
  ACTION_GUIDANCE,
  ACTION_LABELS,
  ActionChip,
  formatDateTime,
  formatMoney,
  formatSignedPercent,
} from "./ui";

const PRIORITY_LABEL: Record<Severity, string> = {
  LOW: "Low",
  MEDIUM: "Medium",
  HIGH: "High",
};

// Plain-language meaning of each backend rule id. Unknown ids fall back to the
// description supplied by the backend.
const RULE_TEXT: Record<string, string> = {
  R01_OWNER_MISSING: "No owner is recorded for the resource.",
  R02_REQUIRED_TAGS_MISSING:
    "One or more required cost-allocation tags are missing.",
  R03_BUDGET_THRESHOLD_BREACH: "Current spend is above the budget threshold.",
  R04_LARGE_UNEXPLAINED_VARIANCE:
    "Spend increased by a large amount and no approved planned change is recorded.",
  R05_MODERATE_UNEXPLAINED_VARIANCE:
    "Spend increased and no approved planned change is recorded.",
  R06_VARIANCE_EXPLAINED_BY_APPROVED_CHANGE:
    "An approved planned change explains the cost increase.",
  R07_NO_FINDINGS: "No rule found an issue for this cost snapshot.",
  R00_INPUT_VALIDATION_FAILED: "The cost snapshot did not pass validation.",
  R90_WORKFLOW_INCOMPLETE: "The review did not finish all steps.",
};

function plainRuleText(ruleId: string, fallback: string): string {
  return RULE_TEXT[ruleId] ?? fallback;
}

function validLlmContent(
  llm: LLMEnhancement | null | undefined,
): LLMExplanationContent | null {
  if (!llm || llm.status !== "SUCCESS" || !llm.content) {
    return null;
  }
  const { summary, reasons, investigation_summary } = llm.content;
  if (typeof summary !== "string" || summary.trim().length === 0) {
    return null;
  }
  if (
    typeof investigation_summary !== "string" ||
    investigation_summary.trim().length === 0
  ) {
    return null;
  }
  if (!Array.isArray(reasons) || reasons.length === 0) {
    return null;
  }
  if (
    !reasons.every(
      (reason) => typeof reason === "string" && reason.trim().length > 0,
    )
  ) {
    return null;
  }
  return llm.content;
}

function businessEnhancedMessage(
  llm: LLMEnhancement | null | undefined,
  llmContent: LLMExplanationContent | null,
): string | null {
  if (llmContent) {
    return null;
  }
  if (llm && llm.status === "SUCCESS") {
    return "A clearer plain-language summary is not available for this review. The standard explanation is shown below.";
  }
  return "A clearer plain-language summary is not available for this review. The deterministic explanation is shown below.";
}

function reviewStatusLabel(workflow: WorkflowContext): string {
  const decision = workflow.final_recommendation;
  if (
    decision?.decision_status === "RECOMMENDED" &&
    workflow.status === "COMPLETED"
  ) {
    return "Review completed";
  }
  if (workflow.validation_result?.is_valid === false) {
    return "Input validation failed";
  }
  if (workflow.status === "INVALID_INPUT") {
    return "Input validation failed";
  }
  if (decision?.decision_status === "INVALID_INPUT") {
    return "Input validation failed";
  }
  if (workflow.status === "PENDING") {
    return "Review pending";
  }
  return "Review incomplete";
}

interface Props {
  workflow: WorkflowContext;
  onSelectAudit: (auditId: string) => void;
  policy?: FinOpsPolicy | null;
  children?: React.ReactNode;
}

export function ReviewResult({
  workflow,
  onSelectAudit,
  policy = null,
  children,
}: Props) {
  const decision = workflow.final_recommendation;
  const explanation = workflow.explanation;
  const event = workflow.validated_event ?? workflow.cost_event;
  const currency = workflow.cost_event.currency;
  const variance = workflow.variance_metrics;
  const ownership = workflow.ownership_status;
  const budget = workflow.budget_flags;
  const llm = explanation?.llm ?? null;
  const llmContent = validLlmContent(llm);
  const enhancedMessage = explanation
    ? businessEnhancedMessage(llm, llmContent)
    : null;
  const statusLabel = reviewStatusLabel(workflow);
  const isRecommended =
    decision !== null &&
    decision.decision_status === "RECOMMENDED" &&
    decision.actions.length > 0;
  const validationInvalid =
    workflow.status === "INVALID_INPUT" ||
    workflow.validation_result?.is_valid === false ||
    decision?.decision_status === "INVALID_INPUT";
  const validationErrors = workflow.validation_result?.errors ?? [];
  const failureReasons = decision?.reasons ?? [];
  const triggeredRules = decision
    ? decision.rule_evaluations.filter((rule) => rule.triggered)
    : [];
  const limitations = explanation?.limitations ?? [];
  const auditReference = workflow.audit_reference;
  const stateMessages =
    validationErrors.length > 0 ? validationErrors : failureReasons;
  const extraErrors = workflow.errors.filter(
    (message) =>
      !stateMessages.some(
        (shown) => message.includes(shown) || shown.includes(message),
      ),
  );

  const budgetUtilisation =
    typeof budget?.budget_utilisation_percent === "number" &&
    Number.isFinite(budget.budget_utilisation_percent)
      ? `${budget.budget_utilisation_percent.toFixed(2)}%`
      : null;

  return (
    <>
      {isRecommended && decision ? (
        <>
          <section className="card result-card decision">
            <div className="result-header">
              <div>
                <h2>Cost Review Result</h2>
                <p className="muted small">
                  {workflow.cost_event.resource_name} ·{" "}
                  {workflow.cost_event.resource_id} · Workflow{" "}
                  {workflow.workflow_id}
                  {workflow.scenario_id ? ` · ${workflow.scenario_id}` : ""} ·{" "}
                  {statusLabel}
                </p>
              </div>
              <div className="priority-summary">
                <span className="field-label">Priority</span>
                <span
                  className={`badge severity-${decision.priority.toLowerCase()} priority-badge`}
                >
                  {PRIORITY_LABEL[decision.priority]}
                </span>
              </div>
            </div>

            <p className="result-outcome">
              {decision.actions.length === 1 && decision.actions[0] === "NO_ACTION"
                ? "No issues need action for this cost snapshot. No configured rule found a finding."
                : `The review found ${decision.actions.length} separate ${
                    decision.actions.length === 1 ? "finding" : "findings"
                  } for this cost snapshot. Each one has its own next step.`}
            </p>

            <h3>Recommendation{decision.actions.length === 1 ? "" : "s"}</h3>
            <ul className="recommendation-list">
              {decision.actions.map((action) => {
                const guide = ACTION_GUIDANCE[action];
                return (
                  <li key={action} className="recommendation-item">
                    <div className="recommendation-head">
                      <ActionChip action={action} />
                      <strong>{guide.title}</strong>
                    </div>
                    <p className="recommendation-desc">{guide.description}</p>
                  </li>
                );
              })}
            </ul>

            <h3>What to do next</h3>
            <ol className="next-step-list">
              {decision.actions.map((action) => (
                <li key={action}>
                  <strong>{ACTION_LABELS[action]}:</strong>{" "}
                  {ACTION_GUIDANCE[action].nextStep}
                </li>
              ))}
            </ol>
            <p className="note info">
              This is a recommendation. No cloud resource or budget is
              automatically changed.
            </p>
          </section>

          <section className="card">
            <h2>Why this recommendation?</h2>
            <p className="muted small">
              Evidence produced by the review for this cost snapshot. Values
              come from the workflow result only.
            </p>

            <div className="kpi-grid">
              {variance ? (
                <>
                  <div className="field">
                    <span className="field-label">Baseline spend</span>
                    <span className="field-value">
                      {formatMoney(variance.baseline_cost, currency)}
                    </span>
                  </div>
                  <div className="field">
                    <span className="field-label">Current spend</span>
                    <span className="field-value">
                      {formatMoney(variance.current_cost, currency)}
                    </span>
                  </div>
                  <div className="field">
                    <span className="field-label">Variance amount</span>
                    <span className="field-value">
                      {formatMoney(variance.absolute_variance, currency)}
                    </span>
                    <span className="field-hint">
                      {variance.direction === "INCREASE"
                        ? "Increase from baseline"
                        : variance.direction === "DECREASE"
                          ? "Decrease from baseline"
                          : "No change from baseline"}
                    </span>
                  </div>
                  <div className="field">
                    <span className="field-label">Variance percentage</span>
                    <span className="field-value">
                      {formatSignedPercent(variance.percentage_variance)}
                    </span>
                  </div>
                  <div className="field">
                    <span className="field-label">Variance severity</span>
                    <span className="field-value">
                      {PRIORITY_LABEL[variance.severity]}
                    </span>
                  </div>
                </>
              ) : (
                <div className="field">
                  <span className="field-label">Spend variance</span>
                  <span className="field-value missing">Not available</span>
                  <span className="field-hint">
                    The review did not produce variance figures.
                  </span>
                </div>
              )}

              {ownership ? (
                <div className="field">
                  <span className="field-label">Ownership and tags</span>
                  <span
                    className={
                      ownership.is_compliant ? "field-value" : "field-value missing"
                    }
                  >
                    {ownership.is_compliant
                      ? "Owner recorded and tags complete"
                      : "Ownership or tag gaps found"}
                  </span>
                  <span className="field-hint">
                    {ownership.is_compliant
                      ? `Owner: ${ownership.owner ?? "recorded"}`
                      : `Missing: ${
                          ownership.missing_metadata.join(", ") ||
                          "owner or required tags"
                        }`}
                  </span>
                </div>
              ) : (
                <div className="field">
                  <span className="field-label">Ownership and tags</span>
                  <span className="field-value missing">Not available</span>
                  <span className="field-hint">
                    The review did not produce ownership findings.
                  </span>
                </div>
              )}

              {budget ? (
                <div className="field">
                  <span className="field-label">Budget</span>
                  <span
                    className={
                      budget.budget_breached ? "field-value missing" : "field-value"
                    }
                  >
                    {budget.budget_breached ? "Above budget" : "Within budget"}
                  </span>
                  <span className="field-hint">
                    {budgetUtilisation
                      ? `${budgetUtilisation} of budget used`
                      : "Budget utilisation not available"}
                    {budget.budget_breached
                      ? ` · over by ${formatMoney(budget.budget_excess, currency)}`
                      : ""}
                  </span>
                </div>
              ) : (
                <div className="field">
                  <span className="field-label">Budget</span>
                  <span className="field-value missing">Not available</span>
                  <span className="field-hint">
                    The review did not produce budget findings.
                  </span>
                </div>
              )}

              {budget ? (
                <div className="field">
                  <span className="field-label">Planned change</span>
                  <span className="field-value">
                    {budget.planned_change
                      ? "Approved planned change recorded"
                      : "None recorded"}
                  </span>
                  <span className="field-hint">
                    {budget.planned_change
                      ? `${budget.change_reference ?? "No change reference"}${
                          budget.change_note ? ` · ${budget.change_note}` : ""
                        }`
                      : "No approved change explains the cost movement."}
                  </span>
                </div>
              ) : null}
            </div>

            <h3>Triggered rules in plain language</h3>
            {triggeredRules.length > 0 ? (
              <ul className="evidence-rule-list">
                {triggeredRules.map((rule) => (
                  <li key={rule.rule_id}>
                    <span>{plainRuleText(rule.rule_id, rule.description)}</span>
                    {rule.reason ? (
                      <span className="muted small"> {rule.reason}</span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted small">No rule was triggered for this review.</p>
            )}

            <h3>Limitations and missing data</h3>
            {limitations.length > 0 ? (
              <ul className="narrative limitations">
                {limitations.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : (
              <p className="muted small">
                No limitations were recorded for this review.
              </p>
            )}
          </section>

          {ownership || budget ? (
            <div className="two-column result-supporting-panels">
              <OwnershipPanel
                event={event}
                ownership={ownership}
                policy={policy}
              />
              <BudgetPanel event={event} budget={budget} />
            </div>
          ) : null}
        </>
      ) : (
        <section className="card result-card">
          <div className="result-header">
            <div>
              <h2>Cost Review Result</h2>
              <p className="muted small">
                {workflow.cost_event.resource_name} ·{" "}
                {workflow.cost_event.resource_id} · Workflow{" "}
                {workflow.workflow_id}
                {workflow.scenario_id ? ` · ${workflow.scenario_id}` : ""} ·{" "}
                {statusLabel}
              </p>
            </div>
          </div>

          {validationInvalid ? (
            <div className="result-state">
              <h3>Input validation failed</h3>
              <p>
                No cost review recommendation was produced because this cost
                snapshot did not pass validation.
              </p>
              {validationErrors.length > 0 ? (
                <ul className="narrative limitations">
                  {validationErrors.map((message) => (
                    <li key={message}>{message}</li>
                  ))}
                </ul>
              ) : failureReasons.length > 0 ? (
                <ul className="narrative limitations">
                  {failureReasons.map((message) => (
                    <li key={message}>{message}</li>
                  ))}
                </ul>
              ) : null}
              {extraErrors.length > 0 ? (
                <p className="note warning">{extraErrors.join(" | ")}</p>
              ) : null}
              <p className="muted small">
                Correct the input and run the cost review again.
              </p>
            </div>
          ) : (
            <div className="result-state">
              <h3>Review incomplete</h3>
              <p>
                This review did not finish, so no recommendation is available.
                No rule result is shown for an incomplete review.
              </p>
              {failureReasons.length > 0 ? (
                <ul className="narrative limitations">
                  {failureReasons.map((message) => (
                    <li key={message}>{message}</li>
                  ))}
                </ul>
              ) : null}
              {extraErrors.length > 0 ? (
                <ul className="narrative limitations">
                  {extraErrors.map((message) => (
                    <li key={message}>{message}</li>
                  ))}
                </ul>
              ) : null}
              {decision === null ? (
                <p className="note warning">No decision output was produced.</p>
              ) : null}
              <p className="muted small">
                Run the cost review again after the problem is fixed.
              </p>
            </div>
          )}
          <p className="note info">
            This workflow only recommends a review path. It does not change any
            cloud resource or budget.
          </p>
        </section>
      )}

      <section className="card">
          <h2>Explanation</h2>
          <p className="muted small">
            The deterministic explanation is always shown. A plain-language
            summary can be added when it passes review validation.
          </p>

          {enhancedMessage ? (
            <p className="note neutral-note">{enhancedMessage}</p>
          ) : null}

          {llmContent ? (
            <div className="enhanced-explanation">
              <h3>Plain-language summary</h3>
              <p className="headline">{llmContent.summary}</p>
              <h3>Key reasons</h3>
              <ul className="narrative">
                {llmContent.reasons.map((line, index) => (
                  <li key={`${index}-${line}`}>{line}</li>
                ))}
              </ul>
              <h3>Investigation summary</h3>
              <p>{llmContent.investigation_summary}</p>
              <p className="muted small">
                This plain-language text rewrites the deterministic findings.
                The recommendation, priority, and evidence do not change.
              </p>
            </div>
          ) : null}

          {explanation ? (
            <>
              <h3>Deterministic explanation</h3>
              <p className="headline">{explanation.headline}</p>
              <ul className="narrative">
                {explanation.narrative.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </>
          ) : (
            <p className="note warning">
              No deterministic explanation was recorded for this review.
            </p>
          )}

        </section>

      {children}

      <section className="card">
        <div className="card-header">
          <div>
            <h2>Review record</h2>
            <p className="muted small">
              Workflow {workflow.workflow_id} · submitted{" "}
              {formatDateTime(workflow.submitted_at)}
              {workflow.completed_at
                ? ` · completed ${formatDateTime(workflow.completed_at)}`
                : ""}
            </p>
          </div>
          {auditReference ? (
            <button
              type="button"
              className="link-button"
              onClick={() => onSelectAudit(auditReference)}
            >
              Open audit record {auditReference}
            </button>
          ) : (
            <span className="muted small">No audit reference recorded.</span>
          )}
        </div>
        {workflow.errors.length > 0 ? (
          <p className="note warning">Errors: {workflow.errors.join(" | ")}</p>
        ) : null}
        <p className="muted small">
          Reviewed spend: {formatMoney(workflow.cost_event.current_cost, currency)}.
          Review records and audit records are held in memory for this server
          session and clear when the API restarts. Agent outputs, raw rules,
          and technical metadata are in Advanced Explainability &amp; Audit.
        </p>
      </section>
        </>
  );
}
