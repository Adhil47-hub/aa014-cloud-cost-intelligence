import type { WorkflowSummary } from "../types";
import { ActionChip, formatDateTime } from "./ui";

interface RecentReviewsProps {
  summaries: WorkflowSummary[];
  loading: boolean;
  error: string | null;
  openingId: string | null;
  selectedWorkflowId: string | null;
  onOpen: (workflowId: string) => void;
  onRefresh: () => void;
  onStartReview: () => void;
}

type ReviewState = "completed" | "invalid" | "incomplete";

function reviewState(summary: WorkflowSummary): ReviewState {
  if (
    summary.status === "INVALID_INPUT" ||
    summary.decision_status === "INVALID_INPUT"
  ) {
    return "invalid";
  }
  if (
    summary.status === "COMPLETED" &&
    summary.decision_status === "RECOMMENDED"
  ) {
    return "completed";
  }
  return "incomplete";
}

function reviewStateBadge(summary: WorkflowSummary): {
  label: string;
  className: string;
} {
  const state = reviewState(summary);
  if (state === "invalid") {
    return { label: "Input validation failed", className: "tag-missing" };
  }
  if (state === "completed") {
    return { label: "Completed", className: "tag-ok" };
  }
  if (summary.status === "PENDING") {
    return { label: "Pending", className: "severity-medium" };
  }
  return { label: "Incomplete", className: "severity-medium" };
}

function sortNewestFirst(summaries: WorkflowSummary[]): WorkflowSummary[] {
  return [...summaries].sort((a, b) => {
    const aTime = Date.parse(a.submitted_at);
    const bTime = Date.parse(b.submitted_at);
    if (Number.isNaN(aTime) || Number.isNaN(bTime)) {
      return 0;
    }
    return bTime - aTime;
  });
}

function noRecommendationText(summary: WorkflowSummary): string {
  const state = reviewState(summary);
  if (state === "invalid") {
    return "No recommendation. The cost snapshot did not pass validation.";
  }
  if (state === "completed") {
    return "No recommendation was recorded for this review.";
  }
  return "No recommendation is available for this review.";
}

export function RecentReviews({
  summaries,
  loading,
  error,
  openingId,
  selectedWorkflowId,
  onOpen,
  onRefresh,
  onStartReview,
}: RecentReviewsProps) {
  const ordered = sortNewestFirst(summaries);
  const opening = openingId !== null;

  return (
    <section className="card">
      <div className="card-header">
        <div>
          <h2>Review history</h2>
          <p className="muted small">
            Completed, invalid, and incomplete workflows from this server
            session. Newest first.
          </p>
        </div>
        <div className="card-header-actions">
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            aria-label="Refresh recent reviews"
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </div>

      <p className="note neutral-note">
        Review history is held in memory for this server session and clears
        when the API restarts.
      </p>
      <p className="muted small">
        Everyone who uses this API server can see the same review history. It
        is not private user history.
      </p>

      {error ? (
        <div className="note warning" role="alert">
          Cannot load recent reviews: {error}
        </div>
      ) : null}

      {loading && ordered.length === 0 ? (
        <p className="muted small" role="status">
          Loading recent reviews...
        </p>
      ) : null}

      {!loading && !error && ordered.length === 0 ? (
        <div className="recent-empty">
          <h3>No reviews yet</h3>
          <p className="muted small">
            Run a cost review. Each run appears here for this server session.
          </p>
          <div className="hero-actions">
            <button type="button" className="primary" onClick={onStartReview}>
              Start a Cost Review
            </button>
          </div>
        </div>
      ) : null}

      {ordered.length > 0 ? (
        <ul className="review-history-list">
          {ordered.map((summary) => {
            const badge = reviewStateBadge(summary);
            const isSelected =
              selectedWorkflowId !== null &&
              selectedWorkflowId === summary.workflow_id;
            const isOpening = openingId === summary.workflow_id;
            const timestamp = summary.completed_at ?? summary.submitted_at;

            return (
              <li
                key={summary.workflow_id}
                className={`review-history-item ${isSelected ? "selected" : ""}`}
              >
                <div className="review-history-main">
                  <div className="review-history-title">
                    {summary.resource_name}
                  </div>
                  <div className="review-history-meta">
                    <span>{summary.resource_id}</span>
                    <span>
                      {summary.completed_at ? "Reviewed" : "Submitted"}{" "}
                      {formatDateTime(timestamp)}
                    </span>
                    <span className={`badge ${badge.className}`}>
                      {badge.label}
                    </span>
                    <span>
                      {summary.scenario_id ?? "Custom cost snapshot"}
                    </span>
                  </div>
                  <div className="review-history-id">
                    Workflow <code className="id-wrap">{summary.workflow_id}</code>
                  </div>
                  {summary.actions.length > 0 ? (
                    <div className="review-history-chips">
                      {summary.actions.map((action) => (
                        <ActionChip key={action} action={action} />
                      ))}
                    </div>
                  ) : (
                    <p className="muted small review-history-none">
                      {noRecommendationText(summary)}
                    </p>
                  )}
                </div>
                <div className="review-history-actions">
                  {isSelected ? (
                    <span className="badge neutral">Selected</span>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => onOpen(summary.workflow_id)}
                    disabled={opening}
                    aria-label={`Open Review ${summary.resource_name}`}
                  >
                    {isOpening ? "Opening..." : "Open Review"}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
