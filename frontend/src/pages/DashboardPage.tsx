import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listSubjects, type Subject } from "../api/subjects";
import { BackendStatus } from "../components/BackendStatus";
import { PlannerSummaryCard } from "../components/PlannerSummaryCard";
import { APP_NAME, MODULE_ITEMS } from "../config/navigation";

export function DashboardPage() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loadingSubjects, setLoadingSubjects] = useState(true);
  const [subjectsError, setSubjectsError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    listSubjects(controller.signal)
      .then((res) => {
        setSubjects(res.items);
        setSubjectsError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setSubjectsError(
            err instanceof Error ? err.message : "Could not load subjects.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingSubjects(false);
      });
    return () => controller.abort();
  }, [attempt]);

  const handleRetrySubjects = () => {
    setLoadingSubjects(true);
    setSubjectsError(null);
    setAttempt((n) => n + 1);
  };

  return (
    <div className="page">
      <section className="panel">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Welcome to {APP_NAME}</h2>
            <p className="body-text">
              Your subject-centric local academic platform. Upload notes once
              under a subject and reuse them across Study Assistant, Visual
              Learning, Exam Mode, Assignment &amp; Research, and the Academic
              Planner.
            </p>
          </div>
          <Link to="/subjects" className="btn-primary">
            Manage Subjects
          </Link>
        </div>
      </section>

      <BackendStatus />

      <section className="panel" aria-label="Your subjects">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Your Subjects</h2>
            <p className="body-text">
              Open a subject workspace to manage its syllabus, documents, and
              connected modules.
            </p>
          </div>
          <Link to="/subjects" className="btn-secondary">
            + Create or View All
          </Link>
        </div>

        {loadingSubjects && (
          <p className="status-detail">Loading subjects...</p>
        )}

        {!loadingSubjects && subjectsError && (
          <div className="planner-inline-error" role="alert">
            <span>Unable to load subjects: {subjectsError}</span>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleRetrySubjects}
            >
              Retry
            </button>
          </div>
        )}

        {!loadingSubjects && !subjectsError && subjects.length === 0 && (
          <div className="notice-box" style={{ marginTop: "0.75rem" }}>
            <strong>Getting started:</strong>
            <ol className="dashboard-onboarding-list">
              <li>Create your first subject under <strong>My Subjects</strong>.</li>
              <li>Add syllabus units and topics to organize your course.</li>
              <li>Upload PDF, DOCX, PPTX, or TXT notes and previous-year papers.</li>
              <li>
                Open any module below to ask questions, generate diagrams or
                flashcards, take mock exams, prepare reports, or track deadlines.
              </li>
            </ol>
          </div>
        )}

        {!loadingSubjects && !subjectsError && subjects.length > 0 && (
          <div className="dashboard-subjects-grid">
            {subjects.slice(0, 6).map((subject) => (
              <Link
                key={subject.id}
                to={`/subjects/${subject.id}`}
                className="module-card"
              >
                <div className="module-card-header">
                  <h3 className="module-card-title">{subject.name}</h3>
                </div>
                <p className="module-card-text">
                  {subject.description || "Open workspace for syllabus & documents."}
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>

      <PlannerSummaryCard />

      <section>
        <h2 className="section-heading">Modules</h2>
        <div className="card-grid">
          {MODULE_ITEMS.map((module) => (
            <Link key={module.id} to={module.path} className="module-card">
              <div className="module-card-header">
                <h3 className="module-card-title">{module.label}</h3>
              </div>
              <p className="module-card-text">{module.description}</p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
