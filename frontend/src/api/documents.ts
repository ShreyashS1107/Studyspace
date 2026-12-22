import { API_BASE_URL } from "./health";

export const DOCUMENT_CATEGORIES = [
  "Syllabus",
  "Notes",
  "Previous Year Papers",
  "Textbook / Reference Material",
  "Assignments",
  "Other",
] as const;

export type DocumentCategory = (typeof DOCUMENT_CATEGORIES)[number];

export interface SubjectDocument {
  id: string;
  subject_id: string;
  unit_id: string | null;
  topic_id: string | null;
  title: string;
  original_filename: string;
  file_extension: string;
  mime_type: string;
  file_size: number;
  category: DocumentCategory;
  description: string | null;
  extraction_status: "pending" | "processing" | "completed" | "partial" | "failed";
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  items: SubjectDocument[];
  total: number;
  offset: number;
  limit: number;
}

export interface DocumentFilters {
  category?: string;
  unit_id?: string;
  topic_id?: string;
}

export interface DocumentUpdateInput {
  title?: string;
  category?: DocumentCategory;
  description?: string | null;
  unit_id?: string | null;
  topic_id?: string | null;
}

async function parseOrThrow<T>(response: Response): Promise<T> {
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

const docsBaseUrl = (subjectId: string) =>
  `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/documents`;

export function getDocumentDownloadUrl(
  subjectId: string,
  documentId: string,
  inline = false,
): string {
  const base = `${docsBaseUrl(subjectId)}/${encodeURIComponent(documentId)}/download`;
  return inline ? `${base}?inline=true` : base;
}

export async function listDocuments(
  subjectId: string,
  filters: DocumentFilters = {},
  signal?: AbortSignal,
): Promise<DocumentListResponse> {
  const params = new URLSearchParams();
  if (filters.category) params.set("category", filters.category);
  if (filters.unit_id) params.set("unit_id", filters.unit_id);
  if (filters.topic_id) params.set("topic_id", filters.topic_id);
  const query = params.toString();
  const url = query ? `${docsBaseUrl(subjectId)}?${query}` : docsBaseUrl(subjectId);

  const response = await fetch(url, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseOrThrow<DocumentListResponse>(response);
}

export async function uploadDocument(
  subjectId: string,
  payload: {
    file: File;
    title: string;
    category: DocumentCategory;
    description?: string;
    unit_id?: string;
    topic_id?: string;
  },
): Promise<SubjectDocument> {
  const form = new FormData();
  form.append("file", payload.file);
  form.append("title", payload.title);
  form.append("category", payload.category);
  if (payload.description?.trim()) {
    form.append("description", payload.description.trim());
  }
  if (payload.unit_id) form.append("unit_id", payload.unit_id);
  if (payload.topic_id) form.append("topic_id", payload.topic_id);

  const response = await fetch(docsBaseUrl(subjectId), {
    method: "POST",
    headers: { Accept: "application/json" },
    body: form,
  });
  return parseOrThrow<SubjectDocument>(response);
}

export async function updateDocument(
  subjectId: string,
  documentId: string,
  input: DocumentUpdateInput,
): Promise<SubjectDocument> {
  const response = await fetch(
    `${docsBaseUrl(subjectId)}/${encodeURIComponent(documentId)}`,
    {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
  return parseOrThrow<SubjectDocument>(response);
}

export async function deleteDocument(
  subjectId: string,
  documentId: string,
): Promise<void> {
  const response = await fetch(
    `${docsBaseUrl(subjectId)}/${encodeURIComponent(documentId)}`,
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
