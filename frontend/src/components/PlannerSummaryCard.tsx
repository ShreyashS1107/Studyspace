import { useEffect, useState } from "react";
import { Link } from "react-router";
import { getPlannerSummary, type PlannerSummary } from "../api/planner";

function formatShortDate(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return isoDate;
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

export function PlannerSummaryCard() {
  const [summary, setSummary] = useState<PlannerSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    getPlannerSummary(4, controller.signal)
      .then((data) => {
        setSummary(data);
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Could not load planner summary.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [attempt]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  };

  return (
    <section className="panel" aria-label="Academic Planner summary">
      <div className="planner-summary-header">
        <div>
          <h2 className="section-title">Academic Planner</h2>
          <p className="body-text">
            Upcoming deadlines and overdue tasks across your subjects.
          </p>
        </div>
        <Link to="/academic-planner" className="btn-secondary">
          Open Planner
        </Link>
      </div>

      {loading && <p className="status-detail">Loading planner summary...</p>}

      {!loading && error && (
        <div className="planner-inline-error">
          <span>Unable to load planner summary: {error}</span>
          <button type="button" className="btn-secondary" onClick={handleRetry}>
            Retry
          </button>
        </div>
      )}

      {!loading && !error && summary && (
        <div className="planner-summary-body">
          <div className="planner-summary-stats">
            <div className="planner-mini-stat">
              <span className="planner-mini-label">Active</span>
              <strong className="planner-mini-value">{summary.total_active}</strong>
            </div>
            <div className="planner-mini-stat">
              <span className="planner-mini-label">Upcoming</span>
              <strong className="planner-mini-value">{summary.upcoming_count}</strong>
            </div>
            <div
              className={`planner-mini-stat ${
                summary.overdue_count > 0 ? "planner-mini-stat--overdue" : ""
              }`}
            >
              <span className="planner-mini-label">Overdue</span>
              <strong className="planner-mini-value">{summary.overdue_count}</strong>
            </div>
            <div className="planner-mini-stat">
              <span className="planner-mini-label">Completed</span>
              <strong className="planner-mini-value">{summary.completed_count}</strong>
            </div>
          </div>

          {summary.next_upcoming.length === 0 ? (
            <p className="status-detail">No upcoming deadlines scheduled.</p>
          ) : (
            <ul className="planner-summary-list">
              {summary.next_upcoming.map((task) => (
                <li key={task.id} className="planner-summary-item">
                  <div>
                    <span className="planner-summary-title">{task.title}</span>
                    <span className="planner-summary-meta">
                      {task.subject_name} · {task.task_type}
                    </span>
                  </div>
                  <span
                    className={`urgency-badge urgency-badge--${task.urgency}`}
                  >
                    {formatShortDate(task.due_date)}
                    {task.due_time ? ` ${task.due_time}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
