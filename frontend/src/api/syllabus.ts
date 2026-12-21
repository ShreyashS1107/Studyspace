import { API_BASE_URL } from "./health";

export interface Unit {
  id: string;
  subject_id: string;
  title: string;
  description: string | null;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface Topic {
  id: string;
  unit_id: string;
  title: string;
  description: string | null;
  position: number;
  created_at: string;
  updated_at: string;
}

export interface UnitInput {
  title: string;
  description?: string | null;
  position?: number;
}

export interface TopicInput {
  title: string;
  description?: string | null;
  position?: number;
}

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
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
  return (await response.json()) as T;
}

async function ensureOk(response: Response): Promise<void> {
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

const unitsUrl = (subjectId: string) =>
  `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/units`;

const topicsUrl = (subjectId: string, unitId: string) =>
  `${unitsUrl(subjectId)}/${encodeURIComponent(unitId)}/topics`;

export async function listUnits(
  subjectId: string,
  signal?: AbortSignal,
): Promise<Unit[]> {
  const response = await fetch(unitsUrl(subjectId), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseJsonOrThrow<Unit[]>(response);
}

export async function createUnit(
  subjectId: string,
  input: UnitInput,
): Promise<Unit> {
  const response = await fetch(unitsUrl(subjectId), {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return parseJsonOrThrow<Unit>(response);
}

export async function updateUnit(
  subjectId: string,
  unitId: string,
  input: Partial<UnitInput>,
): Promise<Unit> {
  const response = await fetch(
    `${unitsUrl(subjectId)}/${encodeURIComponent(unitId)}`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
  return parseJsonOrThrow<Unit>(response);
}

export async function deleteUnit(
  subjectId: string,
  unitId: string,
): Promise<void> {
  const response = await fetch(
    `${unitsUrl(subjectId)}/${encodeURIComponent(unitId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  await ensureOk(response);
}

export async function listTopics(
  subjectId: string,
  unitId: string,
  signal?: AbortSignal,
): Promise<Topic[]> {
  const response = await fetch(topicsUrl(subjectId, unitId), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseJsonOrThrow<Topic[]>(response);
}

export async function createTopic(
  subjectId: string,
  unitId: string,
  input: TopicInput,
): Promise<Topic> {
  const response = await fetch(topicsUrl(subjectId, unitId), {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return parseJsonOrThrow<Topic>(response);
}

export async function updateTopic(
  subjectId: string,
  unitId: string,
  topicId: string,
  input: Partial<TopicInput>,
): Promise<Topic> {
  const response = await fetch(
    `${topicsUrl(subjectId, unitId)}/${encodeURIComponent(topicId)}`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
  return parseJsonOrThrow<Topic>(response);
}

export async function deleteTopic(
  subjectId: string,
  unitId: string,
  topicId: string,
): Promise<void> {
  const response = await fetch(
    `${topicsUrl(subjectId, unitId)}/${encodeURIComponent(topicId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  await ensureOk(response);
}
