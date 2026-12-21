import { API_BASE_URL } from "./health";

export interface Subject {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface SubjectListResponse {
  items: Subject[];
  total: number;
  offset: number;
  limit: number;
}

export interface SubjectCreateInput {
  name: string;
  description?: string | null;
}

export interface SubjectUpdateInput {
  name?: string;
  description?: string | null;
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Keep HTTP status fallback when response body is not JSON.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function listSubjects(
  signal?: AbortSignal,
): Promise<SubjectListResponse> {
  const response = await fetch(`${API_BASE_URL}/api/subjects`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return handleResponse<SubjectListResponse>(response);
}

export async function getSubject(
  subjectId: string,
  signal?: AbortSignal,
): Promise<Subject> {
  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return handleResponse<Subject>(response);
}

export async function createSubject(
  input: SubjectCreateInput,
): Promise<Subject> {
  const response = await fetch(`${API_BASE_URL}/api/subjects`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });
  return handleResponse<Subject>(response);
}

export async function updateSubject(
  subjectId: string,
  input: SubjectUpdateInput,
): Promise<Subject> {
  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<Subject>(response);
}

export async function deleteSubject(subjectId: string): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}`,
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
