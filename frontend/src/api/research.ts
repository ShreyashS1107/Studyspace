import { API_BASE_URL } from "./health";

export const PROJECT_TYPES = [
  "Academic Assignment",
  "Research Report",
  "Presentation",
  "Speech",
  "Debate Preparation",
  "Script",
  "General Academic Writing",
] as const;

export const ARTIFACT_TYPES = [
  "report",
  "presentation",
  "speech",
  "debate",
  "script",
  "article",
  "summary",
] as const;

export type ResearchProjectType = (typeof PROJECT_TYPES)[number];
export type ResearchArtifactType = (typeof ARTIFACT_TYPES)[number];

export interface ResearchStatus {
  subject_id: string;
  ai_provider: string;
  ai_model: string;
  ai_configured: boolean;
  external_search_provider: string;
  external_search_configured: boolean;
  external_search_message: string;
}

export interface ResearchProjectSummary {
  id: string;
  subject_id: string;
  title: string;
  project_type: string;
  description: string | null;
  status: string;
  requirement_count: number;
  source_count: number;
  artifact_count: number;
  created_at: string;
  updated_at: string;
}

export interface AssignmentRequirement {
  id: string;
  requirement_text: string;
  category: string;
  required: boolean;
  position: number;
  completion_status: "pending" | "partial" | "satisfied";
}

export interface ResearchSource {
  id: string;
  source_type: "Internal" | "External";
  document_id: string | null;
  title: string;
  url: string | null;
  publisher: string | null;
  publication_date: string | null;
  verification_status: string;
  locator_label: string | null;
  excerpt: string | null;
  created_at: string;
}

export interface ResearchNote {
  id: string;
  source_id: string | null;
  content: string;
  note_type: string;
  created_at: string;
}

export interface GeneratedArtifact {
  id: string;
  artifact_type: ResearchArtifactType;
  title: string;
  content: Record<string, unknown>;
  citation_style: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface AssignmentReview {
  id: string;
  submitted_doc_id: string | null;
  word_count: number;
  review: Record<string, unknown>;
  created_at: string;
}

export interface ResearchProjectDetail {
  id: string;
  subject_id: string;
  title: string;
  project_type: string;
  description: string | null;
  instructions_text: string | null;
  instructions_doc_id: string | null;
  analysis: Record<string, unknown> | null;
  status: string;
  created_at: string;
  updated_at: string;
  requirements: AssignmentRequirement[];
  sources: ResearchSource[];
  notes: ResearchNote[];
  artifacts: GeneratedArtifact[];
  reviews: AssignmentReview[];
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

const base = (subjectId: string) =>
  `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/research`;

export async function getResearchStatus(
  subjectId: string,
  signal?: AbortSignal,
): Promise<ResearchStatus> {
  const res = await fetch(`${base(subjectId)}/status`, { signal });
  return handleResponse<ResearchStatus>(res);
}

export async function listResearchProjects(
  subjectId: string,
  signal?: AbortSignal,
): Promise<ResearchProjectSummary[]> {
  const res = await fetch(`${base(subjectId)}/projects`, { signal });
  return handleResponse<ResearchProjectSummary[]>(res);
}

export async function createResearchProject(
  subjectId: string,
  input: { title: string; project_type: string; description?: string | null },
): Promise<ResearchProjectDetail> {
  const res = await fetch(`${base(subjectId)}/projects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return handleResponse<ResearchProjectDetail>(res);
}

export async function getResearchProject(
  subjectId: string,
  projectId: string,
  signal?: AbortSignal,
): Promise<ResearchProjectDetail> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}`,
    { signal },
  );
  return handleResponse<ResearchProjectDetail>(res);
}

export async function deleteResearchProject(
  subjectId: string,
  projectId: string,
): Promise<void> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function analyzeInstructions(
  subjectId: string,
  projectId: string,
  instructionsText: string,
): Promise<ResearchProjectDetail> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/analyze`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ instructions_text: instructionsText }),
    },
  );
  return handleResponse<ResearchProjectDetail>(res);
}

export async function updateRequirement(
  subjectId: string,
  projectId: string,
  reqId: string,
  input: { completion_status?: string; requirement_text?: string },
): Promise<AssignmentRequirement> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/requirements/${encodeURIComponent(reqId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<AssignmentRequirement>(res);
}

export async function searchResearchSources(
  subjectId: string,
  projectId: string,
  input: { query: string; include_internal: boolean; include_external: boolean },
): Promise<{
  added_internal: number;
  added_external: number;
  external_configured: boolean;
  external_notice: string | null;
  project: ResearchProjectDetail;
}> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/search`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse(res);
}

export async function addManualSource(
  subjectId: string,
  projectId: string,
  input: { title: string; url?: string; source_type: "External" | "Internal"; excerpt?: string },
): Promise<ResearchSource> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/sources`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<ResearchSource>(res);
}

export async function deleteResearchSource(
  subjectId: string,
  projectId: string,
  sourceId: string,
): Promise<void> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/sources/${encodeURIComponent(sourceId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export async function addResearchNote(
  subjectId: string,
  projectId: string,
  input: { content: string; note_type: "finding" | "synthesis" | "quote" | "outline" },
): Promise<ResearchNote> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/notes`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<ResearchNote>(res);
}

export async function generateArtifact(
  subjectId: string,
  projectId: string,
  input: {
    artifact_type: ResearchArtifactType;
    citation_style?: "APA" | "IEEE";
    target_word_count?: number;
    slide_count?: number;
    instructions?: string;
  },
): Promise<GeneratedArtifact> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/artifacts/generate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<GeneratedArtifact>(res);
}

export async function updateArtifact(
  subjectId: string,
  projectId: string,
  artifactId: string,
  input: { title?: string; content: Record<string, unknown> },
): Promise<GeneratedArtifact> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<GeneratedArtifact>(res);
}

export async function deleteArtifact(
  subjectId: string,
  projectId: string,
  artifactId: string,
): Promise<void> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

export function getPptxExportUrl(
  subjectId: string,
  projectId: string,
  artifactId: string,
): string {
  return `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/export-pptx`;
}

export function getDocxExportUrl(
  subjectId: string,
  projectId: string,
  artifactId: string,
): string {
  return `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/export-docx`;
}

export async function submitAssignmentReview(
  subjectId: string,
  projectId: string,
  submittedText: string,
): Promise<AssignmentReview> {
  const res = await fetch(
    `${base(subjectId)}/projects/${encodeURIComponent(projectId)}/reviews`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ submitted_text: submittedText }),
    },
  );
  return handleResponse<AssignmentReview>(res);
}
