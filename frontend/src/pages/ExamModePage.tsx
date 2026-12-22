import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import {
  createExamSession,
  deleteExamSession,
  evaluatePracticeAnswer,
  type ExamDifficulty,
  type ExamMode,
  type ExamPerformance,
  type ExamQuestionView,
  type ExamResults,
  type ExamScopeType,
  type ExamSession,
  type ExamSessionDetail,
  type ExamStatus,
  getExamPerformance,
  getExamResults,
  getExamSession,
  getExamStatus,
  listExamSessions,
  type QuestionType,
  saveExamAnswer,
  submitExamSession,
} from "../api/exams";
import { listSubjects, type Subject } from "../api/subjects";
import { listTopics, listUnits, type Topic, type Unit } from "../api/syllabus";

interface UnitWithTopics extends Unit {
  topics: Topic[];
}

const ALL_QUESTION_TYPES: QuestionType[] = ["MCQ", "Short Answer", "Long Answer"];

function formatRemaining(seconds: number): string {
  const clamped = Math.max(0, seconds);
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function ExamModePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const paramSubjectId = searchParams.get("subjectId") ?? "";
  const paramSessionId = searchParams.get("sessionId") ?? "";
  const paramView = searchParams.get("view") ?? "";

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState(paramSubjectId);
  const [units, setUnits] = useState<UnitWithTopics[]>([]);
  const [aiStatus, setAiStatus] = useState<ExamStatus | null>(null);
  const [sessions, setSessions] = useState<ExamSession[]>([]);
  const [performance, setPerformance] = useState<ExamPerformance | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  // Active session & results
  const [activeDetail, setActiveDetail] = useState<ExamSessionDetail | null>(null);
  const [results, setResults] = useState<ExamResults | null>(null);
  const [currentIdx, setCurrentIdx] = useState(0);
  const [draftAnswers, setDraftAnswers] = useState<Record<string, string>>({});
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  // Timer state (epoch ms)
  const [nowMs, setNowMs] = useState(() => Date.now());

  // Configuration form
  const [mode, setMode] = useState<ExamMode>("Practice");
  const [scopeType, setScopeType] = useState<ExamScopeType>("full_syllabus");
  const [scopeUnitId, setScopeUnitId] = useState("");
  const [scopeTopicId, setScopeTopicId] = useState("");
  const [questionCount, setQuestionCount] = useState(3);
  const [totalMarksInput, setTotalMarksInput] = useState("");
  const [difficulty, setDifficulty] = useState<ExamDifficulty>("Mixed");
  const [questionTypes, setQuestionTypes] = useState<QuestionType[]>([
    "MCQ",
    "Short Answer",
  ]);
  const [timeLimit, setTimeLimit] = useState("20");
  const [generating, setGenerating] = useState(false);

  const refreshAll = useCallback(() => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  }, []);

  // Load subjects
  useEffect(() => {
    const controller = new AbortController();
    listSubjects(controller.signal)
      .then((res) => {
        setSubjects(res.items);
        if (!selectedSubjectId && res.items.length > 0) {
          setSelectedSubjectId(paramSubjectId || res.items[0].id);
        }
        setError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to load subjects.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [attempt, paramSubjectId, selectedSubjectId]);

  // Load subject-specific data (syllabus, status, sessions, performance)
  useEffect(() => {
    if (!selectedSubjectId) return;
    const controller = new AbortController();
    Promise.all([
      listUnits(selectedSubjectId, controller.signal).then(async (unitItems) => {
        const enriched = await Promise.all(
          unitItems.map(async (u) => ({
            ...u,
            topics: await listTopics(selectedSubjectId, u.id, controller.signal),
          })),
        );
        return enriched;
      }),
      getExamStatus(selectedSubjectId, controller.signal),
      listExamSessions(selectedSubjectId, controller.signal),
      getExamPerformance(selectedSubjectId, controller.signal),
    ])
      .then(([unitRes, statusRes, sessRes, perfRes]) => {
        setUnits(unitRes);
        setAiStatus(statusRes);
        setSessions(sessRes);
        setPerformance(perfRes);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to load Exam Mode data.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selectedSubjectId, attempt]);

  // Recover active session or results after refresh using URL params
  useEffect(() => {
    if (!selectedSubjectId || !paramSessionId) return;
    const controller = new AbortController();
    if (paramView === "results") {
      getExamResults(selectedSubjectId, paramSessionId, controller.signal)
        .then((res) => {
          setResults(res);
          setActiveDetail(null);
        })
        .catch(() => {
          // Fall back to dashboard if session was deleted or still in progress.
        });
    } else {
      getExamSession(selectedSubjectId, paramSessionId, controller.signal)
        .then((detail) => {
          if (detail.session.status === "Evaluated") {
            return getExamResults(selectedSubjectId, paramSessionId, controller.signal).then(
              (res) => {
                setResults(res);
                setActiveDetail(null);
              },
            );
          }
          setActiveDetail(detail);
          setResults(null);
          const initialDrafts: Record<string, string> = {};
          for (const q of detail.questions) {
            if (q.answer?.student_answer) {
              initialDrafts[q.id] = q.answer.student_answer;
            }
          }
          setDraftAnswers(initialDrafts);
        })
        .catch(() => {
          setActiveDetail(null);
        });
    }
    return () => controller.abort();
  }, [selectedSubjectId, paramSessionId, paramView]);

  // Tick timer every second for timed active mock exams
  useEffect(() => {
    if (
      !activeDetail ||
      activeDetail.session.mode !== "Mock Exam" ||
      activeDetail.session.status !== "In Progress" ||
      !activeDetail.session.time_limit_minutes
    ) {
      return;
    }
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [activeDetail]);

  const remainingSeconds = useMemo(() => {
    if (
      !activeDetail ||
      activeDetail.session.mode !== "Mock Exam" ||
      !activeDetail.session.time_limit_minutes
    ) {
      return null;
    }
    const rawStart = activeDetail.session.started_at;
    const utcStart = /(?:Z|[+-]\d{2}:\d{2})$/i.test(rawStart)
      ? rawStart
      : `${rawStart}Z`;
    const startMs = Date.parse(utcStart);
    const endMs = startMs + activeDetail.session.time_limit_minutes * 60 * 1000;
    return Math.floor((endMs - nowMs) / 1000);
  }, [activeDetail, nowMs]);

  const availableTopics = useMemo(() => {
    const selectedUnit = units.find((u) => u.id === scopeUnitId);
    if (selectedUnit) return selectedUnit.topics;
    return units.flatMap((u) => u.topics);
  }, [units, scopeUnitId]);

  const toggleQuestionType = (qt: QuestionType) => {
    setQuestionTypes((prev) =>
      prev.includes(qt) ? prev.filter((x) => x !== qt) : [...prev, qt],
    );
  };

  const handleSelectSubject = (subjId: string) => {
    setSelectedSubjectId(subjId);
    setActiveDetail(null);
    setResults(null);
    setScopeUnitId("");
    setScopeTopicId("");
    setSearchParams({ subjectId: subjId });
  };

  const handleStartExam = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedSubjectId) return;
    if (questionTypes.length === 0) {
      setError("Select at least one question type.");
      return;
    }
    setGenerating(true);
    setError(null);
    setSavedNotice(null);
    try {
      const detail = await createExamSession(selectedSubjectId, {
        mode,
        scope_type: scopeType,
        unit_id: scopeType === "unit" ? scopeUnitId || null : null,
        topic_id: scopeType === "topic" ? scopeTopicId || null : null,
        question_count: questionCount,
        total_marks: totalMarksInput ? Number(totalMarksInput) : null,
        difficulty,
        question_types: questionTypes,
        time_limit_minutes: mode === "Mock Exam" && timeLimit ? Number(timeLimit) : null,
      });
      setActiveDetail(detail);
      setResults(null);
      setCurrentIdx(0);
      setDraftAnswers({});
      setSearchParams({ subjectId: selectedSubjectId, sessionId: detail.session.id });
      refreshAll();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not generate exam.");
    } finally {
      setGenerating(false);
    }
  };

  const handleOpenSession = async (session: ExamSession) => {
    setError(null);
    setSavedNotice(null);
    try {
      if (session.status === "Evaluated") {
        const res = await getExamResults(selectedSubjectId, session.id);
        setResults(res);
        setActiveDetail(null);
        setSearchParams({
          subjectId: selectedSubjectId,
          sessionId: session.id,
          view: "results",
        });
      } else {
        const detail = await getExamSession(selectedSubjectId, session.id);
        setActiveDetail(detail);
        setResults(null);
        setCurrentIdx(0);
        const drafts: Record<string, string> = {};
        for (const q of detail.questions) {
          if (q.answer?.student_answer) drafts[q.id] = q.answer.student_answer;
        }
        setDraftAnswers(drafts);
        setSearchParams({ subjectId: selectedSubjectId, sessionId: session.id });
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not open session.");
    }
  };

  const handleBackToDashboard = () => {
    setActiveDetail(null);
    setResults(null);
    setSavedNotice(null);
    setSearchParams(selectedSubjectId ? { subjectId: selectedSubjectId } : {});
    refreshAll();
  };

  const handleSaveAnswer = async (q: ExamQuestionView) => {
    if (!activeDetail) return;
    const ansText = draftAnswers[q.id] ?? "";
    setBusyAction(true);
    setError(null);
    try {
      await saveExamAnswer(selectedSubjectId, activeDetail.session.id, q.id, ansText);
      const refreshed = await getExamSession(selectedSubjectId, activeDetail.session.id);
      setActiveDetail(refreshed);
      setSavedNotice(`Saved answer for Q${q.question_order}.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not save answer.");
    } finally {
      setBusyAction(false);
    }
  };

  const handleCheckPractice = async (q: ExamQuestionView) => {
    if (!activeDetail) return;
    const ansText = draftAnswers[q.id] ?? "";
    setBusyAction(true);
    setError(null);
    try {
      await evaluatePracticeAnswer(
        selectedSubjectId,
        activeDetail.session.id,
        q.id,
        ansText,
      );
      const refreshed = await getExamSession(selectedSubjectId, activeDetail.session.id);
      setActiveDetail(refreshed);
      setSavedNotice(`Evaluated Q${q.question_order}.`);
      refreshAll();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not evaluate answer.");
    } finally {
      setBusyAction(false);
    }
  };

  const handleSubmitExam = async () => {
    if (!activeDetail) return;
    if (
      activeDetail.session.mode === "Mock Exam" &&
      !window.confirm("Submit this Mock Exam and evaluate all answers?")
    ) {
      return;
    }
    setBusyAction(true);
    setError(null);
    try {
      // Persist any unsaved current draft before submitting
      const currentQ = activeDetail.questions[currentIdx];
      if (
        currentQ &&
        activeDetail.session.status === "In Progress" &&
        !currentQ.answer?.evaluated_at &&
        (draftAnswers[currentQ.id] ?? "").trim()
      ) {
        try {
          await saveExamAnswer(
            selectedSubjectId,
            activeDetail.session.id,
            currentQ.id,
            draftAnswers[currentQ.id],
          );
        } catch {
          // Proceed to submit even if time expired.
        }
      }
      const res = await submitExamSession(selectedSubjectId, activeDetail.session.id);
      setResults(res);
      setActiveDetail(null);
      setSearchParams({
        subjectId: selectedSubjectId,
        sessionId: res.session.id,
        view: "results",
      });
      refreshAll();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not submit exam.");
    } finally {
      setBusyAction(false);
    }
  };

  const handleDeleteSession = async (session: ExamSession) => {
    if (!window.confirm(`Delete session "${session.title}"?`)) return;
    try {
      await deleteExamSession(selectedSubjectId, session.id);
      refreshAll();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete session.");
    }
  };

  const currentQuestion = activeDetail?.questions[currentIdx] ?? null;

  return (
    <div className="page">
      <section className="panel">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Exam Mode</h2>
            <p className="body-text">
              Topic-wise practice, full-syllabus mock exams, rubric-based
              evaluation, and performance tracking.
            </p>
          </div>
          <div className="exam-header-controls">
            <select
              aria-label="Select subject for Exam Mode"
              value={selectedSubjectId}
              onChange={(e) => handleSelectSubject(e.target.value)}
            >
              {subjects.length === 0 && <option value="">No subjects</option>}
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            {aiStatus && (
              <span
                className={`urgency-badge ${
                  aiStatus.configured
                    ? "urgency-badge--completed"
                    : "urgency-badge--overdue"
                }`}
              >
                {aiStatus.configured
                  ? `AI Ready (${aiStatus.model})`
                  : "AI Not Configured"}
              </span>
            )}
          </div>
        </div>
        {error && (
          <div className="planner-inline-error">
            <span>{error}</span>
            <button type="button" className="btn-secondary" onClick={refreshAll}>
              Retry
            </button>
          </div>
        )}
      </section>

      {subjects.length === 0 && !loading && (
        <section className="panel">
          <p className="body-text">
            Create a subject in <strong>My Subjects</strong> before using Exam
            Mode.
          </p>
        </section>
      )}

      {/* --- Active Exam View --- */}
      {activeDetail && currentQuestion && (
        <section className="panel">
          <div className="planner-header">
            <div>
              <h3 className="section-title">{activeDetail.session.title}</h3>
              <p className="planner-task-meta">
                {activeDetail.session.mode} · {activeDetail.session.scope_label}{" "}
                · {activeDetail.session.total_marks} marks ·{" "}
                {activeDetail.session.answered_count}/
                {activeDetail.session.question_count} answered
              </p>
            </div>
            <div className="form-actions">
              {remainingSeconds !== null && (
                <span
                  className={`urgency-badge ${
                    remainingSeconds <= 60
                      ? "urgency-badge--overdue"
                      : "urgency-badge--approaching"
                  }`}
                >
                  Time left: {formatRemaining(remainingSeconds)}
                </span>
              )}
              <button
                type="button"
                className="btn-secondary"
                onClick={handleBackToDashboard}
              >
                Back to Dashboard
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={handleSubmitExam}
                disabled={busyAction}
              >
                {activeDetail.session.mode === "Mock Exam"
                  ? "Submit Exam"
                  : "Finish & View Results"}
              </button>
            </div>
          </div>

          {activeDetail.session.material_notice && (
            <div className="notice-box">{activeDetail.session.material_notice}</div>
          )}

          {savedNotice && (
            <div className="planner-feedback">
              <span>{savedNotice}</span>
              <button
                type="button"
                className="btn-link"
                onClick={() => setSavedNotice(null)}
              >
                Dismiss
              </button>
            </div>
          )}

          <div className="exam-q-nav">
            {activeDetail.questions.map((q, idx) => {
              const isEvaluated = Boolean(q.answer?.evaluated_at);
              const isSaved = Boolean(q.answer?.student_answer?.trim());
              return (
                <button
                  key={q.id}
                  type="button"
                  className={`exam-q-pill ${
                    idx === currentIdx ? "exam-q-pill--active" : ""
                  } ${
                    isEvaluated
                      ? "exam-q-pill--evaluated"
                      : isSaved
                        ? "exam-q-pill--saved"
                        : ""
                  }`}
                  onClick={() => setCurrentIdx(idx)}
                >
                  Q{q.question_order}
                </button>
              );
            })}
          </div>

          <article className="exam-question-card">
            <div className="planner-task-top">
              <span className="planner-task-meta">
                Question {currentQuestion.question_order} of{" "}
                {activeDetail.session.question_count} ·{" "}
                {currentQuestion.topic_label || "General"}
              </span>
              <div className="planner-badges">
                <span className="placeholder-tag">
                  {currentQuestion.question_type}
                </span>
                <span className="placeholder-tag">
                  {currentQuestion.marks} marks
                </span>
                <span className="placeholder-tag">
                  {currentQuestion.difficulty}
                </span>
                <span
                  className={`urgency-badge ${
                    currentQuestion.grounding_type === "material_grounded"
                      ? "urgency-badge--completed"
                      : "urgency-badge--approaching"
                  }`}
                >
                  {currentQuestion.grounding_type === "material_grounded"
                    ? "Material-grounded"
                    : "Supplementary"}
                </span>
              </div>
            </div>

            <p className="exam-question-text">{currentQuestion.question_text}</p>

            {currentQuestion.question_type === "MCQ" && currentQuestion.options ? (
              <div className="exam-options">
                {currentQuestion.options.map((opt) => {
                  const letter = opt.trim().charAt(0).toUpperCase();
                  const val = draftAnswers[currentQuestion.id] ?? "";
                  const checked = val === letter || val === opt;
                  return (
                    <label key={opt} className="exam-option">
                      <input
                        type="radio"
                        name={`q-${currentQuestion.id}`}
                        value={letter}
                        checked={checked}
                        disabled={Boolean(currentQuestion.answer?.evaluated_at)}
                        onChange={() =>
                          setDraftAnswers((prev) => ({
                            ...prev,
                            [currentQuestion.id]: letter,
                          }))
                        }
                      />
                      <span>{opt}</span>
                    </label>
                  );
                })}
              </div>
            ) : (
              <textarea
                rows={5}
                className="exam-textarea"
                aria-label="Your answer"
                placeholder="Write your answer here..."
                value={draftAnswers[currentQuestion.id] ?? ""}
                disabled={Boolean(currentQuestion.answer?.evaluated_at)}
                onChange={(e) =>
                  setDraftAnswers((prev) => ({
                    ...prev,
                    [currentQuestion.id]: e.target.value,
                  }))
                }
              />
            )}

            <div className="form-actions">
              {!currentQuestion.answer?.evaluated_at && (
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={busyAction}
                  onClick={() => handleSaveAnswer(currentQuestion)}
                >
                  Save Answer
                </button>
              )}
              {activeDetail.session.mode === "Practice" &&
                !currentQuestion.answer?.evaluated_at && (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busyAction}
                    onClick={() => handleCheckPractice(currentQuestion)}
                  >
                    Check Answer
                  </button>
                )}
              {currentIdx > 0 && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setCurrentIdx((i) => i - 1)}
                >
                  ← Previous
                </button>
              )}
              {currentIdx < activeDetail.questions.length - 1 && (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setCurrentIdx((i) => i + 1)}
                >
                  Next →
                </button>
              )}
            </div>

            {currentQuestion.answer?.evaluated_at && (
              <div className="exam-feedback-box">
                <strong>
                  Score: {currentQuestion.answer.marks_awarded} /{" "}
                  {currentQuestion.marks} marks
                </strong>
                <p>{currentQuestion.answer.evaluation_feedback}</p>
                {currentQuestion.expected_answer && (
                  <p>
                    <strong>Expected answer:</strong>{" "}
                    {currentQuestion.expected_answer}
                  </p>
                )}
                {currentQuestion.marking_rubric && (
                  <p>
                    <strong>Rubric:</strong> {currentQuestion.marking_rubric}
                  </p>
                )}
                {currentQuestion.answer.missing_key_points.length > 0 && (
                  <div>
                    <strong>Missing points:</strong>
                    <ul>
                      {currentQuestion.answer.missing_key_points.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {currentQuestion.source_references.length > 0 && (
                  <p className="planner-task-meta">
                    Sources:{" "}
                    {currentQuestion.source_references
                      .map((r) =>
                        r.locator_label
                          ? `${r.document_title} (${r.locator_label})`
                          : r.document_title,
                      )
                      .join(", ")}
                  </p>
                )}
              </div>
            )}
          </article>
        </section>
      )}

      {/* --- Results View --- */}
      {results && !activeDetail && (
        <section className="panel">
          <div className="planner-header">
            <div>
              <h3 className="section-title">Results: {results.session.title}</h3>
              <p className="planner-task-meta">{results.disclaimer}</p>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleBackToDashboard}
            >
              Back to Exam Dashboard
            </button>
          </div>

          <div className="planner-overview-grid">
            <div className="planner-stat-card">
              <span className="planner-stat-label">Marks Obtained</span>
              <strong className="planner-stat-value">
                {results.marks_obtained} / {results.total_marks}
              </strong>
            </div>
            <div className="planner-stat-card">
              <span className="planner-stat-label">Percentage</span>
              <strong className="planner-stat-value">
                {results.percentage}%
              </strong>
            </div>
            <div className="planner-stat-card">
              <span className="planner-stat-label">Questions</span>
              <strong className="planner-stat-value">
                {results.questions.length}
              </strong>
            </div>
          </div>

          {results.topic_breakdown.length > 0 && (
            <div className="exam-section">
              <h4 className="section-heading">Topic-wise Performance</h4>
              <div className="planner-task-list">
                {results.topic_breakdown.map((tb) => (
                  <div key={tb.topic_label} className="planner-summary-item">
                    <span>
                      <strong>{tb.topic_label}</strong> ({tb.attempts} attempts)
                    </span>
                    <span>
                      {tb.marks_obtained}/{tb.max_marks} ({tb.accuracy_pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="exam-section">
            <h4 className="section-heading">Question-wise Evaluation</h4>
            <div className="planner-task-list">
              {results.questions.map((q) => (
                <article key={q.id} className="exam-question-card">
                  <div className="planner-task-top">
                    <strong>
                      Q{q.question_order}. {q.question_text}
                    </strong>
                    <span className="urgency-badge urgency-badge--upcoming">
                      {q.answer?.marks_awarded ?? 0} / {q.marks}
                    </span>
                  </div>
                  <p className="planner-task-meta">
                    Your answer: {q.answer?.student_answer || "(No answer)"}
                  </p>
                  {q.answer?.evaluation_feedback && (
                    <p>{q.answer.evaluation_feedback}</p>
                  )}
                  {q.expected_answer && (
                    <p>
                      <strong>Expected:</strong> {q.expected_answer}
                    </p>
                  )}
                  {q.marking_rubric && (
                    <p className="planner-task-meta">
                      <strong>Rubric:</strong> {q.marking_rubric}
                    </p>
                  )}
                  {q.answer && q.answer.missing_key_points.length > 0 && (
                    <p className="planner-task-meta">
                      Missing: {q.answer.missing_key_points.join("; ")}
                    </p>
                  )}
                  {q.source_references.length > 0 && (
                    <p className="planner-task-meta">
                      Sources:{" "}
                      {q.source_references
                        .map((r) =>
                          r.locator_label
                            ? `${r.document_title} (${r.locator_label})`
                            : r.document_title,
                        )
                        .join(", ")}
                    </p>
                  )}
                </article>
              ))}
            </div>
          </div>
        </section>
      )}

      {/* --- Dashboard & Configuration --- */}
      {!activeDetail && !results && selectedSubjectId && (
        <>
          <section className="panel">
            <h3 className="section-title">Start New Practice or Mock Exam</h3>
            <form className="planner-form" onSubmit={handleStartExam}>
              <div className="planner-form-grid">
                <label className="form-field">
                  <span>Mode</span>
                  <select
                    value={mode}
                    onChange={(e) => setMode(e.target.value as ExamMode)}
                  >
                    <option value="Practice">Practice</option>
                    <option value="Mock Exam">Mock Exam</option>
                  </select>
                </label>

                <label className="form-field">
                  <span>Scope</span>
                  <select
                    value={scopeType}
                    onChange={(e) => setScopeType(e.target.value as ExamScopeType)}
                  >
                    <option value="full_syllabus">Full Syllabus</option>
                    <option value="unit">Selected Unit</option>
                    <option value="topic">Selected Topic</option>
                  </select>
                </label>

                {(scopeType === "unit" || scopeType === "topic") && (
                  <label className="form-field">
                    <span>Unit</span>
                    <select
                      value={scopeUnitId}
                      onChange={(e) => {
                        setScopeUnitId(e.target.value);
                        setScopeTopicId("");
                      }}
                      required={scopeType === "unit"}
                    >
                      <option value="">Select unit</option>
                      {units.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.title}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                {scopeType === "topic" && (
                  <label className="form-field">
                    <span>Topic</span>
                    <select
                      value={scopeTopicId}
                      onChange={(e) => setScopeTopicId(e.target.value)}
                      required
                    >
                      <option value="">Select topic</option>
                      {availableTopics.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.title}
                        </option>
                      ))}
                    </select>
                  </label>
                )}

                <label className="form-field">
                  <span>Questions</span>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={questionCount}
                    onChange={(e) => setQuestionCount(Number(e.target.value))}
                  />
                </label>

                <label className="form-field">
                  <span>Total Marks (optional)</span>
                  <input
                    type="number"
                    min={1}
                    max={200}
                    placeholder="Auto"
                    value={totalMarksInput}
                    onChange={(e) => setTotalMarksInput(e.target.value)}
                  />
                </label>

                <label className="form-field">
                  <span>Difficulty</span>
                  <select
                    value={difficulty}
                    onChange={(e) =>
                      setDifficulty(e.target.value as ExamDifficulty)
                    }
                  >
                    <option value="Easy">Easy</option>
                    <option value="Medium">Medium</option>
                    <option value="Hard">Hard</option>
                    <option value="Mixed">Mixed</option>
                  </select>
                </label>

                {mode === "Mock Exam" && (
                  <label className="form-field">
                    <span>Time Limit (minutes)</span>
                    <input
                      type="number"
                      min={1}
                      max={300}
                      value={timeLimit}
                      onChange={(e) => setTimeLimit(e.target.value)}
                    />
                  </label>
                )}
              </div>

              <div className="exam-type-checks">
                <span>Question types:</span>
                {ALL_QUESTION_TYPES.map((qt) => (
                  <label key={qt} className="exam-check-label">
                    <input
                      type="checkbox"
                      checked={questionTypes.includes(qt)}
                      onChange={() => toggleQuestionType(qt)}
                    />
                    <span>{qt}</span>
                  </label>
                ))}
              </div>

              <div className="form-actions">
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={generating}
                >
                  {generating ? "Generating questions..." : `Start ${mode}`}
                </button>
              </div>
            </form>
          </section>

          {performance && (
            <section className="panel">
              <h3 className="section-title">Performance Overview</h3>
              <div className="planner-overview-grid">
                <div className="planner-stat-card">
                  <span className="planner-stat-label">Total Sessions</span>
                  <strong className="planner-stat-value">
                    {performance.total_sessions}
                  </strong>
                </div>
                <div className="planner-stat-card">
                  <span className="planner-stat-label">Evaluated Answers</span>
                  <strong className="planner-stat-value">
                    {performance.total_evaluated_answers}
                  </strong>
                </div>
                <div className="planner-stat-card">
                  <span className="planner-stat-label">Overall Accuracy</span>
                  <strong className="planner-stat-value">
                    {performance.overall_accuracy_pct !== null
                      ? `${performance.overall_accuracy_pct}%`
                      : "—"}
                  </strong>
                </div>
              </div>

              {performance.weak_topics.length > 0 && (
                <div className="exam-section">
                  <h4 className="section-heading">Weak Topics (Needs Revision)</h4>
                  <div className="planner-task-list">
                    {performance.weak_topics.map((wt) => (
                      <div
                        key={wt.topic_label}
                        className="planner-task-card planner-task-card--overdue"
                      >
                        <div>
                          <strong>{wt.topic_label}</strong>
                          <p className="planner-task-meta">{wt.reason}</p>
                          {wt.recommended_documents.length > 0 && (
                            <p className="planner-task-meta">
                              Recommended: {wt.recommended_documents.join(", ")}
                            </p>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}

          <section className="panel">
            <h3 className="section-title">Session History</h3>
            {sessions.length === 0 ? (
              <p className="status-detail">
                No exam or practice sessions yet for this subject.
              </p>
            ) : (
              <div className="planner-task-list">
                {sessions.map((s) => (
                  <div key={s.id} className="planner-summary-item">
                    <div>
                      <span className="planner-summary-title">{s.title}</span>
                      <span className="planner-summary-meta">
                        {s.mode} · {s.status} · {s.question_count} questions ·{" "}
                        {s.marks_obtained !== null
                          ? `${s.marks_obtained}/${s.total_marks} (${s.percentage}%)`
                          : `${s.total_marks} marks`}
                      </span>
                    </div>
                    <div className="form-actions">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleOpenSession(s)}
                      >
                        {s.status === "Evaluated" ? "View Results" : "Resume"}
                      </button>
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => handleDeleteSession(s)}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
