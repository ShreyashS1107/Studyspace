import { API_BASE_URL } from "./health";

export type ExtractionStatus =
  | "pending"
  | "processing"
  | "completed"
  | "partial"
  | "failed";

export interface ExtractionStatusResponse {
  document_id: string;
  status: ExtractionStatus;
  character_count: number;
  segment_count: number;
  page_count: number | null;
  slide_count: number | null;
  extractor_name: string | null;
  extractor_version: string | null;
  extracted_at: string | null;
  error_code: string | null;
  error_message: string | null;
  updated_at: string | null;
}

export interface TextSegment {
  id: string;
  sequence_number: number;
  locator_type: string;
  locator_index: number;
  locator_label: string | null;
  text: string;
}

export interface ExtractionSegmentsResponse {
  document_id: string;
  status: ExtractionStatus;
  items: TextSegment[];
  total: number;
  offset: number;
  limit: number;
}

export interface ExtractionContentResponse {
  document_id: string;
  status: ExtractionStatus;
  character_count: number;
  extracted_text: string;
}

const docBaseUrl = (subjectId: string, documentId: string) =>
  `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/documents/${encodeURIComponent(documentId)}`;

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

export async function getExtractionStatus(
  subjectId: string,
  documentId: string,
  signal?: AbortSignal,
): Promise<ExtractionStatusResponse> {
  const response = await fetch(`${docBaseUrl(subjectId, documentId)}/extraction`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseOrThrow<ExtractionStatusResponse>(response);
}

export async function triggerExtraction(
  subjectId: string,
  documentId: string,
): Promise<ExtractionStatusResponse> {
  const response = await fetch(`${docBaseUrl(subjectId, documentId)}/extract`, {
    method: "POST",
    headers: { Accept: "application/json" },
  });
  return parseOrThrow<ExtractionStatusResponse>(response);
}

export async function getExtractionSegments(
  subjectId: string,
  documentId: string,
  offset = 0,
  limit = 20,
  signal?: AbortSignal,
): Promise<ExtractionSegmentsResponse> {
  const url = `${docBaseUrl(subjectId, documentId)}/extraction/segments?offset=${offset}&limit=${limit}`;
  const response = await fetch(url, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseOrThrow<ExtractionSegmentsResponse>(response);
}

export async function getExtractionContent(
  subjectId: string,
  documentId: string,
  signal?: AbortSignal,
): Promise<ExtractionContentResponse> {
  const response = await fetch(
    `${docBaseUrl(subjectId, documentId)}/extraction/content`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return parseOrThrow<ExtractionContentResponse>(response);
}
