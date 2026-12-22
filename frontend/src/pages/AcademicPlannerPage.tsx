import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import {
  type AcademicTask,
  createTask,
  deleteTask,
  getPlannerSummary,
  listTasks,
  type PlannerSummary,
  TASK_PRIORITIES,
  TASK_STATUSES,
  TASK_TYPES,
  type TaskPriority,
  type TaskStatus,
  type TaskType,
  updateTask,
} from "../api/planner";
import { listSubjects, type Subject } from "../api/subjects";

type PlannerTab = "upcoming" | "calendar" | "completed";

interface TaskFormState {
  subject_id: string;
  title: string;
  description: string;
  task_type: TaskType;
  due_date: string;
  due_time: string;
  status: TaskStatus;
  priority: TaskPriority;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatReadableDate(isoDate: string): string {
  const [y, m, d] = isoDate.split("-").map(Number);
  if (!y || !m || !d) return isoDate;
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function urgencyLabel(urgency: AcademicTask["urgency"]): string {
  switch (urgency) {
    case "overdue":
      return "Overdue";
    case "due_today":
      return "Due today";
    case "approaching":
      return "Due soon";
    case "completed":
      return "Completed";
    default:
      return "Upcoming";
  }
}

function emptyForm(defaultSubjectId = ""): TaskFormState {
  return {
    subject_id: defaultSubjectId,
    title: "",
    description: "",
    task_type: "Assignment",
    due_date: toIsoDate(new Date()),
    due_time: "",
    status: "Pending",
    priority: "Medium",
  };
}

export function AcademicPlannerPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [tasks, setTasks] = useState<AcademicTask[]>([]);
  const [summary, setSummary] = useState<PlannerSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const [activeTab, setActiveTab] = useState<PlannerTab>("upcoming");

  // Filters
  const [filterSubject, setFilterSubject] = useState(
    () => searchParams.get("subjectId") ?? "",
  );
  const [filterType, setFilterType] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [filterPriority, setFilterPriority] = useState("");
  const [filterFrom, setFilterFrom] = useState("");
  const [filterTo, setFilterTo] = useState("");

  // Create / Edit form
  const [showForm, setShowForm] = useState(false);
  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [form, setForm] = useState<TaskFormState>(emptyForm());
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Calendar state
  const [now] = useState(() => new Date());
  const [calendarYear, setCalendarYear] = useState(() => now.getFullYear());
  const [calendarMonth, setCalendarMonth] = useState(() => now.getMonth());
  const [selectedDate, setSelectedDate] = useState(() => toIsoDate(now));

  const reload = useCallback(() => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      listSubjects(controller.signal),
      listTasks(
        {
          subject_id: filterSubject || undefined,
          task_type: filterType || undefined,
          status: filterStatus || undefined,
          priority: filterPriority || undefined,
          due_from: filterFrom || undefined,
          due_to: filterTo || undefined,
        },
        controller.signal,
      ),
      getPlannerSummary(5, controller.signal),
    ])
      .then(([subjectData, taskData, summaryData]) => {
        setSubjects(subjectData.items);
        setTasks(taskData);
        setSummary(summaryData);
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load Academic Planner data.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    attempt,
    filterSubject,
    filterType,
    filterStatus,
    filterPriority,
    filterFrom,
    filterTo,
  ]);

  const activeTasks = useMemo(
    () => tasks.filter((t) => t.status !== "Completed"),
    [tasks],
  );
  const completedTasks = useMemo(
    () => tasks.filter((t) => t.status === "Completed"),
    [tasks],
  );

  const overdueActive = useMemo(
    () => activeTasks.filter((t) => t.urgency === "overdue"),
    [activeTasks],
  );
  const approachingActive = useMemo(
    () =>
      activeTasks.filter(
        (t) => t.urgency === "due_today" || t.urgency === "approaching",
      ),
    [activeTasks],
  );

  const hasFilters = Boolean(
    filterSubject ||
      filterType ||
      filterStatus ||
      filterPriority ||
      filterFrom ||
      filterTo,
  );

  const clearFilters = () => {
    setFilterSubject("");
    setFilterType("");
    setFilterStatus("");
    setFilterPriority("");
    setFilterFrom("");
    setFilterTo("");
    setSearchParams({});
  };

  const openCreateForm = () => {
    setEditingTaskId(null);
    setForm(emptyForm(subjects[0]?.id ?? ""));
    setFormError(null);
    setShowForm(true);
  };

  const openEditForm = (task: AcademicTask) => {
    setEditingTaskId(task.id);
    setForm({
      subject_id: task.subject_id,
      title: task.title,
      description: task.description ?? "",
      task_type: task.task_type,
      due_date: task.due_date,
      due_time: task.due_time ?? "",
      status: task.status,
      priority: task.priority,
    });
    setFormError(null);
    setShowForm(true);
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingTaskId(null);
    setFormError(null);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const trimmedTitle = form.title.trim();
    if (!form.subject_id) {
      setFormError("Please select a subject.");
      return;
    }
    if (!trimmedTitle) {
      setFormError("Task title is required.");
      return;
    }
    if (!form.due_date) {
      setFormError("Due date is required.");
      return;
    }

    setSubmitting(true);
    try {
      const payload = {
        subject_id: form.subject_id,
        title: trimmedTitle,
        description: form.description.trim() || null,
        task_type: form.task_type,
        due_date: form.due_date,
        due_time: form.due_time.trim() || null,
        status: form.status,
        priority: form.priority,
      };
      if (editingTaskId) {
        await updateTask(editingTaskId, payload);
        setFeedback("Task updated.");
      } else {
        await createTask(payload);
        setFeedback("Task created.");
      }
      closeForm();
      reload();
    } catch (err: unknown) {
      setFormError(err instanceof Error ? err.message : "Could not save task.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleQuickStatus = async (task: AcademicTask, status: TaskStatus) => {
    try {
      await updateTask(task.id, { status });
      setFeedback(
        status === "Completed"
          ? `"${task.title}" marked completed.`
          : `"${task.title}" updated to ${status}.`,
      );
      reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not update status.");
    }
  };

  const handleDelete = async (task: AcademicTask) => {
    if (!window.confirm(`Delete task "${task.title}"?`)) return;
    try {
      await deleteTask(task.id);
      setFeedback(`"${task.title}" deleted.`);
      reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete task.");
    }
  };

  // Calendar grid generation
  const tasksByDate = useMemo(() => {
    const map = new Map<string, AcademicTask[]>();
    for (const task of tasks) {
      const existing = map.get(task.due_date) ?? [];
      existing.push(task);
      map.set(task.due_date, existing);
    }
    return map;
  }, [tasks]);

  const calendarCells = useMemo(() => {
    const firstDay = new Date(calendarYear, calendarMonth, 1);
    const daysInMonth = new Date(calendarYear, calendarMonth + 1, 0).getDate();
    const startWeekday = firstDay.getDay();
    const cells: Array<{ dateStr: string | null; day: number | null }> = [];
    for (let i = 0; i < startWeekday; i += 1) {
      cells.push({ dateStr: null, day: null });
    }
    for (let day = 1; day <= daysInMonth; day += 1) {
      const m = String(calendarMonth + 1).padStart(2, "0");
      const d = String(day).padStart(2, "0");
      cells.push({ dateStr: `${calendarYear}-${m}-${d}`, day });
    }
    return cells;
  }, [calendarYear, calendarMonth]);

  const monthLabel = new Date(calendarYear, calendarMonth, 1).toLocaleDateString(
    undefined,
    { month: "long", year: "numeric" },
  );

  const shiftMonth = (delta: number) => {
    const next = new Date(calendarYear, calendarMonth + delta, 1);
    setCalendarYear(next.getFullYear());
    setCalendarMonth(next.getMonth());
  };

  const selectedDateTasks = tasksByDate.get(selectedDate) ?? [];
  const todayIso = toIsoDate(now);

  const renderTaskCard = (task: AcademicTask) => (
    <article
      key={task.id}
      className={`planner-task-card planner-task-card--${task.urgency}`}
    >
      <div className="planner-task-main">
        <div className="planner-task-top">
          <h3 className="planner-task-title">{task.title}</h3>
          <div className="planner-badges">
            <span className={`urgency-badge urgency-badge--${task.urgency}`}>
              {urgencyLabel(task.urgency)}
            </span>
            <span
              className={`priority-badge priority-badge--${task.priority.toLowerCase()}`}
            >
              {task.priority}
            </span>
            <span className="placeholder-tag">{task.task_type}</span>
          </div>
        </div>
        <div className="planner-task-meta">
          <strong>{task.subject_name}</strong>
          <span> · Due {formatReadableDate(task.due_date)}</span>
          {task.due_time && <span> at {task.due_time}</span>}
          <span> · Status: {task.status}</span>
        </div>
        {task.description && (
          <p className="planner-task-desc">{task.description}</p>
        )}
      </div>

      <div className="planner-task-actions">
        <select
          aria-label={`Change status for ${task.title}`}
          className="planner-status-select"
          value={task.status}
          onChange={(e) =>
            handleQuickStatus(task, e.target.value as TaskStatus)
          }
        >
          {TASK_STATUSES.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>

        {task.status !== "Completed" ? (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => handleQuickStatus(task, "Completed")}
          >
            Complete
          </button>
        ) : (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => handleQuickStatus(task, "Pending")}
          >
            Reopen
          </button>
        )}
        <button
          type="button"
          className="btn-secondary"
          onClick={() => openEditForm(task)}
        >
          Edit
        </button>
        <button
          type="button"
          className="btn-danger"
          onClick={() => handleDelete(task)}
        >
          Delete
        </button>
      </div>
    </article>
  );

  return (
    <div className="page">
      <section className="panel">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Academic Planner</h2>
            <p className="body-text">
              Manage assignments, tests, exams, and study tasks across your
              subjects.
            </p>
          </div>
          <button
            type="button"
            className="btn-primary"
            onClick={openCreateForm}
            disabled={subjects.length === 0 && !loading}
          >
            + Add Task
          </button>
        </div>

        {summary && (
          <div className="planner-overview-grid">
            <div className="planner-stat-card">
              <span className="planner-stat-label">Total Active</span>
              <strong className="planner-stat-value">
                {summary.total_active}
              </strong>
            </div>
            <div className="planner-stat-card">
              <span className="planner-stat-label">Upcoming Deadlines</span>
              <strong className="planner-stat-value">
                {summary.upcoming_count}
              </strong>
            </div>
            <div
              className={`planner-stat-card ${
                summary.overdue_count > 0 ? "planner-stat-card--overdue" : ""
              }`}
            >
              <span className="planner-stat-label">Overdue Tasks</span>
              <strong className="planner-stat-value">
                {summary.overdue_count}
              </strong>
            </div>
            <div className="planner-stat-card">
              <span className="planner-stat-label">Completed Tasks</span>
              <strong className="planner-stat-value">
                {summary.completed_count}
              </strong>
            </div>
          </div>
        )}

        {!loading && !error && (overdueActive.length > 0 || approachingActive.length > 0) && (
          <div className="planner-reminder-banner" role="status">
            <strong>Deadline reminders:</strong>{" "}
            {overdueActive.length > 0 && (
              <span className="reminder-overdue">
                {overdueActive.length} overdue task
                {overdueActive.length === 1 ? "" : "s"}
              </span>
            )}
            {overdueActive.length > 0 && approachingActive.length > 0 && " · "}
            {approachingActive.length > 0 && (
              <span className="reminder-approaching">
                {approachingActive.length} due within 3 days
              </span>
            )}
          </div>
        )}

        {feedback && (
          <div className="planner-feedback" role="status">
            <span>{feedback}</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => setFeedback(null)}
            >
              Dismiss
            </button>
          </div>
        )}

        {subjects.length === 0 && !loading && !error && (
          <div className="notice-box">
            Create at least one subject in <strong>My Subjects</strong> before
            adding planner tasks.
          </div>
        )}
      </section>

      {showForm && (
        <section className="panel" aria-label={editingTaskId ? "Edit task" : "Create task"}>
          <h3 className="section-title">
            {editingTaskId ? "Edit Task" : "New Academic Task"}
          </h3>
          {formError && <p className="error-text">{formError}</p>}
          <form className="planner-form" onSubmit={handleSubmit}>
            <div className="planner-form-grid">
              <label className="form-field">
                <span>Subject *</span>
                <select
                  value={form.subject_id}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, subject_id: e.target.value }))
                  }
                  required
                >
                  <option value="">Select subject</option>
                  {subjects.map((subj) => (
                    <option key={subj.id} value={subj.id}>
                      {subj.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="form-field">
                <span>Title *</span>
                <input
                  type="text"
                  value={form.title}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, title: e.target.value }))
                  }
                  placeholder="e.g., Unit 2 Assignment"
                  maxLength={200}
                  required
                />
              </label>

              <label className="form-field">
                <span>Task Type</span>
                <select
                  value={form.task_type}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      task_type: e.target.value as TaskType,
                    }))
                  }
                >
                  {TASK_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </label>

              <label className="form-field">
                <span>Priority</span>
                <select
                  value={form.priority}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      priority: e.target.value as TaskPriority,
                    }))
                  }
                >
                  {TASK_PRIORITIES.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </label>

              <label className="form-field">
                <span>Due Date *</span>
                <input
                  type="date"
                  value={form.due_date}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, due_date: e.target.value }))
                  }
                  required
                />
              </label>

              <label className="form-field">
                <span>Due Time (optional)</span>
                <input
                  type="time"
                  value={form.due_time}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, due_time: e.target.value }))
                  }
                />
              </label>

              <label className="form-field">
                <span>Status</span>
                <select
                  value={form.status}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      status: e.target.value as TaskStatus,
                    }))
                  }
                >
                  {TASK_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="form-field">
              <span>Description (optional)</span>
              <textarea
                rows={2}
                value={form.description}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, description: e.target.value }))
                }
                placeholder="Notes, instructions, or deliverables..."
              />
            </label>

            <div className="form-actions">
              <button
                type="submit"
                className="btn-primary"
                disabled={submitting}
              >
                {submitting
                  ? "Saving..."
                  : editingTaskId
                    ? "Save Changes"
                    : "Create Task"}
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={closeForm}
                disabled={submitting}
              >
                Cancel
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="panel">
        <div className="planner-filters">
          <select
            aria-label="Filter by subject"
            value={filterSubject}
            onChange={(e) => {
              const val = e.target.value;
              setFilterSubject(val);
              setSearchParams(val ? { subjectId: val } : {});
            }}
          >
            <option value="">All subjects</option>
            {subjects.map((subj) => (
              <option key={subj.id} value={subj.id}>
                {subj.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by task type"
            value={filterType}
            onChange={(e) => setFilterType(e.target.value)}
          >
            <option value="">All types</option>
            {TASK_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
          >
            <option value="">All statuses</option>
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by priority"
            value={filterPriority}
            onChange={(e) => setFilterPriority(e.target.value)}
          >
            <option value="">All priorities</option>
            {TASK_PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>

          <input
            type="date"
            aria-label="Due from date"
            value={filterFrom}
            onChange={(e) => setFilterFrom(e.target.value)}
          />
          <input
            type="date"
            aria-label="Due to date"
            value={filterTo}
            onChange={(e) => setFilterTo(e.target.value)}
          />

          {hasFilters && (
            <button
              type="button"
              className="btn-secondary"
              onClick={clearFilters}
            >
              Clear Filters
            </button>
          )}
        </div>

        <div className="planner-tabs" role="tablist" aria-label="Planner views">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "upcoming"}
            className={`planner-tab ${
              activeTab === "upcoming" ? "planner-tab--active" : ""
            }`}
            onClick={() => setActiveTab("upcoming")}
          >
            Upcoming ({activeTasks.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "calendar"}
            className={`planner-tab ${
              activeTab === "calendar" ? "planner-tab--active" : ""
            }`}
            onClick={() => setActiveTab("calendar")}
          >
            Calendar
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "completed"}
            className={`planner-tab ${
              activeTab === "completed" ? "planner-tab--active" : ""
            }`}
            onClick={() => setActiveTab("completed")}
          >
            Completed ({completedTasks.length})
          </button>
        </div>

        {loading && <p className="status-detail">Loading tasks...</p>}

        {!loading && error && (
          <div className="planner-inline-error">
            <span>Error loading planner: {error}</span>
            <button type="button" className="btn-secondary" onClick={reload}>
              Retry
            </button>
          </div>
        )}

        {!loading && !error && activeTab === "upcoming" && (
          <div className="planner-task-list">
            {activeTasks.length === 0 ? (
              <p className="status-detail">
                {hasFilters
                  ? "No active tasks match your filters."
                  : "No active tasks yet. Click \"+ Add Task\" to schedule one."}
              </p>
            ) : (
              activeTasks.map(renderTaskCard)
            )}
          </div>
        )}

        {!loading && !error && activeTab === "completed" && (
          <div className="planner-task-list">
            {completedTasks.length === 0 ? (
              <p className="status-detail">
                {hasFilters
                  ? "No completed tasks match your filters."
                  : "No completed tasks yet."}
              </p>
            ) : (
              completedTasks.map(renderTaskCard)
            )}
          </div>
        )}

        {!loading && !error && activeTab === "calendar" && (
          <div className="calendar-layout">
            <div className="calendar-toolbar">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => shiftMonth(-1)}
              >
                ← Prev
              </button>
              <h3 className="section-title">{monthLabel}</h3>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => shiftMonth(1)}
              >
                Next →
              </button>
            </div>

            <div className="calendar-grid">
              {WEEKDAYS.map((day) => (
                <div key={day} className="calendar-weekday">
                  {day}
                </div>
              ))}
              {calendarCells.map((cell, idx) => {
                if (!cell.dateStr || cell.day === null) {
                  return <div key={`empty-${idx}`} className="calendar-cell calendar-cell--empty" />;
                }
                const dayTasks = tasksByDate.get(cell.dateStr) ?? [];
                const isSelected = cell.dateStr === selectedDate;
                const isToday = cell.dateStr === todayIso;
                return (
                  <button
                    key={cell.dateStr}
                    type="button"
                    className={`calendar-cell ${
                      isSelected ? "calendar-cell--selected" : ""
                    } ${isToday ? "calendar-cell--today" : ""}`}
                    onClick={() => setSelectedDate(cell.dateStr!)}
                  >
                    <span className="calendar-day-num">{cell.day}</span>
                    {dayTasks.length > 0 && (
                      <div className="calendar-dots">
                        {dayTasks.slice(0, 3).map((t) => (
                          <span
                            key={t.id}
                            className={`calendar-chip urgency-badge--${t.urgency}`}
                          >
                            {t.title}
                          </span>
                        ))}
                        {dayTasks.length > 3 && (
                          <span className="calendar-more">
                            +{dayTasks.length - 3} more
                          </span>
                        )}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>

            <div className="calendar-inspector">
              <h4 className="section-heading">
                Tasks for {formatReadableDate(selectedDate)}
              </h4>
              {selectedDateTasks.length === 0 ? (
                <p className="status-detail">No tasks scheduled for this date.</p>
              ) : (
                <div className="planner-task-list">
                  {selectedDateTasks.map(renderTaskCard)}
                </div>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
