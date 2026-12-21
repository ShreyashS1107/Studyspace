import { type FormEvent, useEffect, useState } from "react";
import { Link } from "react-router";
import {
  createSubject,
  listSubjects,
  type Subject,
} from "../api/subjects";

export function SubjectsPage() {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    listSubjects(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setSubjects(data.items);
        setTotal(data.total);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : "Failed to load subjects");
        setLoading(false);
      });

    return () => controller.abort();
  }, [attempt]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      setFormError("Subject name is required.");
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      const created = await createSubject({
        name: trimmedName,
        description: description.trim() || null,
      });
      setSubjects((prev) => [created, ...prev]);
      setTotal((prev) => prev + 1);
      setName("");
      setDescription("");
    } catch (err: unknown) {
      setFormError(
        err instanceof Error ? err.message : "Failed to create subject",
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page">
      <section className="panel">
        <h2 className="section-title">Add Subject</h2>
        <form className="subject-form" onSubmit={handleSubmit}>
          <label className="form-field">
            <span className="form-label">Subject Name *</span>
            <input
              type="text"
              className="form-input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., Data Structures & Algorithms"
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
              placeholder="Brief overview or course code"
              maxLength={2000}
              rows={2}
            />
          </label>

          {formError && (
            <p className="status-detail status-detail--error" role="alert">
              {formError}
            </p>
          )}

          <div>
            <button
              type="submit"
              className="primary-button"
              disabled={submitting}
            >
              {submitting ? "Adding..." : "Add Subject"}
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="status-row">
          <h2 className="section-title">Subjects ({total})</h2>
          {error && (
            <button
              type="button"
              className="retry-button"
              onClick={handleRetry}
            >
              Retry
            </button>
          )}
        </div>

        {loading && <p className="body-text">Loading subjects...</p>}

        {!loading && error && (
          <div className="notice-box notice-box--error" role="alert">
            <strong>Failed to load subjects:</strong> {error}
          </div>
        )}

        {!loading && !error && subjects.length === 0 && (
          <p className="body-text">
            No subjects yet. Use the form above to add your first subject.
          </p>
        )}

        {!loading && !error && subjects.length > 0 && (
          <div className="card-grid subjects-grid">
            {subjects.map((subject) => (
              <Link
                key={subject.id}
                to={`/subjects/${subject.id}`}
                className="module-card"
              >
                <h3 className="module-card-title">{subject.name}</h3>
                <p className="module-card-text">
                  {subject.description || "No description provided."}
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
