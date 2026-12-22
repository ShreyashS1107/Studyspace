import { type FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  deleteSubject,
  getSubject,
  type Subject,
  updateSubject,
} from "../api/subjects";
import { DocumentLibrarySection } from "../components/DocumentLibrarySection";
import { SubjectSearchSection } from "../components/SubjectSearchSection";
import { SyllabusSection } from "../components/SyllabusSection";

export function SubjectDetailPage() {
  const { subjectId } = useParams<{ subjectId: string }>();
  const navigate = useNavigate();

  const [subject, setSubject] = useState<Subject | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!subjectId) return;
    const controller = new AbortController();

    getSubject(subjectId, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setSubject(data);
        setName(data.name);
        setDescription(data.description ?? "");
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Failed to load subject");
        setLoading(false);
      });

    return () => controller.abort();
  }, [subjectId, attempt]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  };

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!subject) return;

    const trimmedName = name.trim();
    if (!trimmedName) {
      setActionError("Subject name is required.");
      return;
    }

    setSaving(true);
    setActionError(null);
    try {
      const updated = await updateSubject(subject.id, {
        name: trimmedName,
        description: description.trim() || null,
      });
      setSubject(updated);
      setName(updated.name);
      setDescription(updated.description ?? "");
      setEditing(false);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to update subject",
      );
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!subject) return;
    const confirmed = window.confirm(
      `Delete "${subject.name}"? This will also permanently delete its syllabus, uploaded documents, conversations, learning resources, exam sessions, research projects, and planner tasks.`,
    );
    if (!confirmed) return;

    setDeleting(true);
    setActionError(null);
    try {
      await deleteSubject(subject.id);
      navigate("/subjects", { replace: true });
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to delete subject",
      );
      setDeleting(false);
    }
  };

  return (
    <div className="page">
      <section className="panel">
        <Link to="/subjects" className="back-link back-link--top">
          Back to My Subjects
        </Link>

        {loading && <p className="body-text">Loading subject...</p>}

        {!loading && error && (
          <div className="notice-box notice-box--error" role="alert">
            <div className="status-row">
              <span>
                <strong>Error:</strong> {error}
              </span>
              <button
                type="button"
                className="retry-button"
                onClick={handleRetry}
              >
                Retry
              </button>
            </div>
          </div>
        )}

        {!loading && !error && subject && !editing && (
          <>
            <div className="status-row detail-header">
              <h2 className="section-title">{subject.name}</h2>
              <div className="status-actions">
                <button
                  type="button"
                  className="retry-button"
                  onClick={() => {
                    setActionError(null);
                    setEditing(true);
                  }}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className="danger-button"
                  onClick={() => void handleDelete()}
                  disabled={deleting}
                >
                  {deleting ? "Deleting..." : "Delete"}
                </button>
              </div>
            </div>

            <p className="body-text">
              {subject.description || "No description provided."}
            </p>

            {actionError && (
              <p className="status-detail status-detail--error" role="alert">
                {actionError}
              </p>
            )}

            <dl className="meta-list">
              <div>
                <dt>Subject ID</dt>
                <dd>
                  <code>{subject.id}</code>
                </dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{new Date(subject.created_at).toLocaleString()}</dd>
              </div>
              <div>
                <dt>Updated</dt>
                <dd>{new Date(subject.updated_at).toLocaleString()}</dd>
              </div>
            </dl>
          </>
        )}

        {!loading && !error && subject && editing && (
          <form className="subject-form detail-header" onSubmit={handleSave}>
            <h2 className="section-title">Edit Subject</h2>

            <label className="form-field">
              <span className="form-label">Subject Name *</span>
              <input
                type="text"
                className="form-input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={200}
                required
              />
            </label>

            <label className="form-field">
              <span className="form-label">Description (optional)</span>
              <textarea
                className="form-input form-textarea"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                maxLength={2000}
                rows={3}
              />
            </label>

            {actionError && (
              <p className="status-detail status-detail--error" role="alert">
                {actionError}
              </p>
            )}

            <div className="status-actions">
              <button type="submit" className="primary-button" disabled={saving}>
                {saving ? "Saving..." : "Save Changes"}
              </button>
              <button
                type="button"
                className="retry-button"
                onClick={() => {
                  setName(subject.name);
                  setDescription(subject.description ?? "");
                  setActionError(null);
                  setEditing(false);
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </section>

      {!loading && !error && subject && (
        <>
          <section className="panel" aria-label="Subject modules">
            <h2 className="section-title">Open Subject in Modules</h2>
            <p className="body-text">
              All modules below reuse <strong>{subject.name}</strong>&apos;s
              shared syllabus and uploaded document library.
            </p>
            <div className="subject-quick-links">
              <span className="subject-quick-label">Launch:</span>
              <Link
                to={`/study-assistant?subjectId=${encodeURIComponent(subject.id)}`}
                className="btn-secondary"
              >
                Study Assistant
              </Link>
              <Link
                to={`/visual-learning?subjectId=${encodeURIComponent(subject.id)}`}
                className="btn-secondary"
              >
                Visual Learning
              </Link>
              <Link
                to={`/exam-mode?subjectId=${encodeURIComponent(subject.id)}`}
                className="btn-secondary"
              >
                Exam Mode
              </Link>
              <Link
                to={`/assignment-research?subjectId=${encodeURIComponent(subject.id)}`}
                className="btn-secondary"
              >
                Assignment &amp; Research
              </Link>
              <Link
                to={`/academic-planner?subjectId=${encodeURIComponent(subject.id)}`}
                className="btn-secondary"
              >
                Academic Planner
              </Link>
            </div>
          </section>
          <SubjectSearchSection subjectId={subject.id} />
          <SyllabusSection subjectId={subject.id} />
          <DocumentLibrarySection subjectId={subject.id} />
        </>
      )}
    </div>
  );
}
