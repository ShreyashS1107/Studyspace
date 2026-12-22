import { API_BASE_URL } from "./health";
import type { DocumentCategory } from "./documents";

export interface SearchResultItem {
  chunk_id: string;
  document_id: string;
  document_title: string;
  original_filename: string;
  category: DocumentCategory;
  segment_id: string;
  locator_type: string;
  locator_index: number;
  locator_label: string | null;
  snippet: string;
  rank: number;
  score: number;
}

export interface SearchResponse {
  subject_id: string;
  query: string;
  total: number;
  offset: number;
  limit: number;
  items: SearchResultItem[];
}

export interface SearchStatusResponse {
  subject_id: string;
  fts5_available: boolean;
  total_eligible_documents: number;
  indexed_documents: number;
  documents_needing_indexing: number;
  total_chunks_indexed: number;
}

export interface ChunkGenerateResponse {
  status: string;
  document_id: string;
  total_segments: number;
  chunks_generated: number;
  characters_processed: number;
}

export interface SearchFilters {
  category?: string;
  unit_id?: string;
  topic_id?: string;
  document_id?: string;
  offset?: number;
  limit?: number;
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

export async function getSearchStatus(
  subjectId: string,
  signal?: AbortSignal,
): Promise<SearchStatusResponse> {
  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/search/status`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return parseOrThrow<SearchStatusResponse>(response);
}

export async function searchSubject(
  subjectId: string,
  query: string,
  filters: SearchFilters = {},
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const params = new URLSearchParams({ q: query });
  if (filters.category) params.set("category", filters.category);
  if (filters.unit_id) params.set("unit_id", filters.unit_id);
  if (filters.topic_id) params.set("topic_id", filters.topic_id);
  if (filters.document_id) params.set("document_id", filters.document_id);
  if (filters.offset !== undefined) params.set("offset", String(filters.offset));
  if (filters.limit !== undefined) params.set("limit", String(filters.limit));

  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/search?${params.toString()}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return parseOrThrow<SearchResponse>(response);
}

export async function generateDocumentChunks(
  subjectId: string,
  documentId: string,
): Promise<ChunkGenerateResponse> {
  const response = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/documents/${encodeURIComponent(documentId)}/chunks/generate`,
    {
      method: "POST",
      headers: { Accept: "application/json" },
    },
  );
  return parseOrThrow<ChunkGenerateResponse>(response);
}
