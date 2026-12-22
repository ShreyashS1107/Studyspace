import { API_BASE_URL } from "./health";
import type { ExamSourceRef } from "./exams";

export type LearningResourceType =
  | "concept_explanation"
  | "flowchart"
  | "concept_diagram"
  | "mind_map"
  | "flashcards";

export type LearningComplexity = "simple" | "standard" | "detailed";
export type FlashcardReviewStatus = "new" | "understood" | "needs_revision";

export interface FlashcardProgressItem {
  card_id: string;
  review_status: FlashcardReviewStatus;
  review_count: number;
  last_reviewed_at: string;
}

export interface LearningResourceSummary {
  id: string;
  subject_id: string;
  unit_id: string | null;
  topic_id: string | null;
  title: string;
  resource_type: LearningResourceType;
  complexity: LearningComplexity;
  scope_label: string;
  grounding_type: "material_grounded" | "supplementary";
  source_count: number;
  card_count: number | null;
  created_at: string;
  updated_at: string;
}

export interface LearningResourceResponse {
  id: string;
  subject_id: string;
  unit_id: string | null;
  topic_id: string | null;
  title: string;
  resource_type: LearningResourceType;
  complexity: LearningComplexity;
  scope_label: string;
  content: Record<string, unknown>;
  source_references: ExamSourceRef[];
  grounding_type: "material_grounded" | "supplementary";
  material_notice: string | null;
  flashcard_progress: Record<string, FlashcardProgressItem>;
  created_at: string;
  updated_at: string;
}

export interface LearningStatus {
  subject_id: string;
  provider: string;
  model: string;
  configured: boolean;
}

export interface CreateResourceInput {
  title?: string | null;
  resource_type: LearningResourceType;
  complexity: LearningComplexity;
  unit_id?: string | null;
  topic_id?: string | null;
  card_count?: number;
}

async function handleResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (
        body.detail &&
        typeof body.detail === "object" &&
        "message" in body.detail &&
        typeof (body.detail as { message?: unknown }).message === "string"
      ) {
        detail = (body.detail as { message: string }).message;
      }
    } catch {
      // keep fallback
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function getLearningStatus(
  subjectId: string,
  signal?: AbortSignal,
): Promise<LearningStatus> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/status`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<LearningStatus>(res);
}

export async function listLearningResources(
  subjectId: string,
  resourceType?: string,
  signal?: AbortSignal,
): Promise<LearningResourceSummary[]> {
  const qs = resourceType
    ? `?resource_type=${encodeURIComponent(resourceType)}`
    : "";
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/resources${qs}`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<LearningResourceSummary[]>(res);
}

export async function createLearningResource(
  subjectId: string,
  input: CreateResourceInput,
): Promise<LearningResourceResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/resources`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<LearningResourceResponse>(res);
}

export async function getLearningResource(
  subjectId: string,
  resourceId: string,
  signal?: AbortSignal,
): Promise<LearningResourceResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/resources/${encodeURIComponent(resourceId)}`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<LearningResourceResponse>(res);
}

export async function deleteLearningResource(
  subjectId: string,
  resourceId: string,
): Promise<void> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/resources/${encodeURIComponent(resourceId)}`,
    { method: "DELETE", headers: { Accept: "application/json" } },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function updateFlashcardProgress(
  subjectId: string,
  resourceId: string,
  cardId: string,
  reviewStatus: FlashcardReviewStatus,
): Promise<FlashcardProgressItem> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/learning/resources/${encodeURIComponent(resourceId)}/flashcards/${encodeURIComponent(cardId)}/progress`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ review_status: reviewStatus }),
    },
  );
  return handleResponse<FlashcardProgressItem>(res);
}
