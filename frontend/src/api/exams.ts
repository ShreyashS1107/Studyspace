import { API_BASE_URL } from "./health";

export type ExamMode = "Practice" | "Mock Exam";
export type ExamScopeType = "topic" | "unit" | "full_syllabus";
export type ExamDifficulty = "Easy" | "Medium" | "Hard" | "Mixed";
export type QuestionType = "MCQ" | "Short Answer" | "Long Answer";

export interface ExamSourceRef {
  document_id: string;
  document_title: string;
  original_filename: string;
  locator_label: string | null;
  chunk_id: string | null;
  segment_id: string | null;
}

export interface ExamAnswerView {
  id: string;
  student_answer: string;
  marks_awarded: number | null;
  evaluation_feedback: string | null;
  missing_key_points: string[];
  suggested_improvements: string | null;
  evaluated_at: string | null;
  submitted_at: string;
}

export interface ExamQuestionView {
  id: string;
  session_id: string;
  question_order: number;
  question_text: string;
  question_type: QuestionType;
  options: string[] | null;
  marks: number;
  difficulty: string;
  grounding_type: "material_grounded" | "supplementary";
  unit_id: string | null;
  topic_id: string | null;
  topic_label: string | null;
  source_references: ExamSourceRef[];
  expected_answer: string | null;
  marking_rubric: string | null;
  answer: ExamAnswerView | null;
}

export interface ExamSession {
  id: string;
  subject_id: string;
  title: string;
  mode: ExamMode;
  scope_type: ExamScopeType;
  scope_unit_id: string | null;
  scope_topic_id: string | null;
  scope_label: string;
  difficulty: ExamDifficulty;
  question_count: number;
  total_marks: number;
  time_limit_minutes: number | null;
  status: "In Progress" | "Submitted" | "Evaluated" | "Abandoned";
  material_notice: string | null;
  started_at: string;
  submitted_at: string | null;
  completed_at: string | null;
  marks_obtained: number | null;
  percentage: number | null;
  answered_count: number;
  evaluated_count: number;
}

export interface ExamSessionDetail {
  session: ExamSession;
  questions: ExamQuestionView[];
}

export interface ExamTopicBreakdown {
  topic_label: string;
  topic_id: string | null;
  attempts: number;
  marks_obtained: number;
  max_marks: number;
  accuracy_pct: number;
}

export interface ExamResults {
  session: ExamSession;
  marks_obtained: number;
  total_marks: number;
  percentage: number;
  questions: ExamQuestionView[];
  topic_breakdown: ExamTopicBreakdown[];
  disclaimer: string;
}

export interface WeakTopicRecommendation extends ExamTopicBreakdown {
  reason: string;
  recommended_documents: string[];
}

export interface ExamPerformance {
  subject_id: string;
  total_sessions: number;
  evaluated_sessions: number;
  total_evaluated_answers: number;
  overall_marks_obtained: number;
  overall_max_marks: number;
  overall_accuracy_pct: number | null;
  by_topic: ExamTopicBreakdown[];
  by_question_type: Array<{
    question_type: string;
    attempts: number;
    marks_obtained: number;
    max_marks: number;
    accuracy_pct: number;
  }>;
  by_difficulty: Array<{
    difficulty: string;
    attempts: number;
    marks_obtained: number;
    max_marks: number;
    accuracy_pct: number;
  }>;
  weak_topics: WeakTopicRecommendation[];
}

export interface ExamStatus {
  subject_id: string;
  provider: string;
  model: string;
  configured: boolean;
}

export interface ExamCreateInput {
  title?: string | null;
  mode: ExamMode;
  scope_type: ExamScopeType;
  unit_id?: string | null;
  topic_id?: string | null;
  question_count: number;
  total_marks?: number | null;
  difficulty: ExamDifficulty;
  question_types: QuestionType[];
  time_limit_minutes?: number | null;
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
      // Keep status fallback.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function getExamStatus(
  subjectId: string,
  signal?: AbortSignal,
): Promise<ExamStatus> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/status`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<ExamStatus>(res);
}

export async function getExamPerformance(
  subjectId: string,
  signal?: AbortSignal,
): Promise<ExamPerformance> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/performance`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<ExamPerformance>(res);
}

export async function listExamSessions(
  subjectId: string,
  signal?: AbortSignal,
): Promise<ExamSession[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<ExamSession[]>(res);
}

export async function createExamSession(
  subjectId: string,
  input: ExamCreateInput,
): Promise<ExamSessionDetail> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(input),
    },
  );
  return handleResponse<ExamSessionDetail>(res);
}

export async function getExamSession(
  subjectId: string,
  sessionId: string,
  signal?: AbortSignal,
): Promise<ExamSessionDetail> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<ExamSessionDetail>(res);
}

export async function saveExamAnswer(
  subjectId: string,
  sessionId: string,
  questionId: string,
  studentAnswer: string,
): Promise<{ id: string; question_id: string; student_answer: string; submitted_at: string }> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}/questions/${encodeURIComponent(questionId)}/answer`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ student_answer: studentAnswer }),
    },
  );
  return handleResponse(res);
}

export async function evaluatePracticeAnswer(
  subjectId: string,
  sessionId: string,
  questionId: string,
  studentAnswer: string,
): Promise<ExamQuestionView> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}/questions/${encodeURIComponent(questionId)}/evaluate`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ student_answer: studentAnswer }),
    },
  );
  return handleResponse<ExamQuestionView>(res);
}

export async function submitExamSession(
  subjectId: string,
  sessionId: string,
): Promise<ExamResults> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}/submit`,
    { method: "POST", headers: { Accept: "application/json" } },
  );
  return handleResponse<ExamResults>(res);
}

export async function getExamResults(
  subjectId: string,
  sessionId: string,
  signal?: AbortSignal,
): Promise<ExamResults> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}/results`,
    { headers: { Accept: "application/json" }, signal },
  );
  return handleResponse<ExamResults>(res);
}

export async function deleteExamSession(
  subjectId: string,
  sessionId: string,
): Promise<void> {
  const res = await fetch(
    `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}/exams/${encodeURIComponent(sessionId)}`,
    { method: "DELETE", headers: { Accept: "application/json" } },
  );
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
}
