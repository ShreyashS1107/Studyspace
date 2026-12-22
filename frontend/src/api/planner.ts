import { API_BASE_URL } from "./health";

export const TASK_TYPES = [
  "Assignment",
  "Test",
  "Exam",
  "Study Task",
  "Project",
  "Other",
] as const;

export const TASK_STATUSES = ["Pending", "In Progress", "Completed"] as const;

export const TASK_PRIORITIES = ["Low", "Medium", "High"] as const;

export type TaskType = (typeof TASK_TYPES)[number];
export type TaskStatus = (typeof TASK_STATUSES)[number];
export type TaskPriority = (typeof TASK_PRIORITIES)[number];
export type TaskUrgency =
  | "completed"
  | "overdue"
  | "due_today"
  | "approaching"
  | "upcoming";

export interface AcademicTask {
  id: string;
  subject_id: string;
  subject_name: string;
  title: string;
  description: string | null;
  task_type: TaskType;
  due_date: string;
  due_time: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  urgency: TaskUrgency;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface PlannerSummary {
  total_active: number;
  upcoming_count: number;
  approaching_count: number;
  overdue_count: number;
  completed_count: number;
  next_upcoming: AcademicTask[];
}

export interface TaskFilters {
  subject_id?: string;
  task_type?: string;
  status?: string;
  priority?: string;
  due_from?: string;
  due_to?: string;
}

export interface TaskCreateInput {
  subject_id: string;
  title: string;
  description?: string | null;
  task_type: TaskType;
  due_date: string;
  due_time?: string | null;
  status?: TaskStatus;
  priority?: TaskPriority;
}

export interface TaskUpdateInput {
  subject_id?: string;
  title?: string;
  description?: string | null;
  task_type?: TaskType;
  due_date?: string;
  due_time?: string | null;
  status?: TaskStatus;
  priority?: TaskPriority;
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail) && body.detail.length > 0) {
        const first = body.detail[0] as { msg?: string };
        if (first.msg) detail = first.msg;
      }
    } catch {
      // Keep HTTP status fallback.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function getPlannerSummary(
  nextLimit = 5,
  signal?: AbortSignal,
): Promise<PlannerSummary> {
  const response = await fetch(
    `${API_BASE_URL}/api/planner/summary?next_limit=${nextLimit}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return handleResponse<PlannerSummary>(response);
}

export async function listTasks(
  filters: TaskFilters = {},
  signal?: AbortSignal,
): Promise<AcademicTask[]> {
  const params = new URLSearchParams();
  if (filters.subject_id) params.set("subject_id", filters.subject_id);
  if (filters.task_type) params.set("task_type", filters.task_type);
  if (filters.status) params.set("status", filters.status);
  if (filters.priority) params.set("priority", filters.priority);
  if (filters.due_from) params.set("due_from", filters.due_from);
  if (filters.due_to) params.set("due_to", filters.due_to);
  const qs = params.toString();
  const response = await fetch(
    `${API_BASE_URL}/api/planner/tasks${qs ? `?${qs}` : ""}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return handleResponse<AcademicTask[]>(response);
}

export async function createTask(input: TaskCreateInput): Promise<AcademicTask> {
  const response = await fetch(`${API_BASE_URL}/api/planner/tasks`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });
  return handleResponse<AcademicTask>(response);
}

export async function updateTask(
  taskId: string,
  input: TaskUpdateInput,
): Promise<AcademicTask> {
  const response = await fetch(
    `${API_BASE_URL}/api/planner/tasks/${encodeURIComponent(taskId)}`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<AcademicTask>(response);
}

export async function deleteTask(taskId: string): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/planner/tasks/${encodeURIComponent(taskId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Keep HTTP status fallback.
    }
    throw new Error(detail);
  }
}
