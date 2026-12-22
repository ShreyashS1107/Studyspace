import { type FormEvent, useEffect, useState } from "react";
import {
  createTopic,
  createUnit,
  deleteTopic,
  deleteUnit,
  listTopics,
  listUnits,
  type Topic,
  type Unit,
  updateTopic,
  updateUnit,
} from "../api/syllabus";

interface SyllabusSectionProps {
  subjectId: string;
}

export function SyllabusSection({ subjectId }: SyllabusSectionProps) {
  const [units, setUnits] = useState<Unit[]>([]);
  const [topicsByUnit, setTopicsByUnit] = useState<Record<string, Topic[]>>({});
  const [expandedUnits, setExpandedUnits] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  // Add unit form state
  const [newUnitTitle, setNewUnitTitle] = useState("");
  const [newUnitDescription, setNewUnitDescription] = useState("");
  const [addingUnit, setAddingUnit] = useState(false);
  const [unitFormError, setUnitFormError] = useState<string | null>(null);

  // Edit unit state
  const [editingUnitId, setEditingUnitId] = useState<string | null>(null);
  const [editUnitTitle, setEditUnitTitle] = useState("");
  const [editUnitDescription, setEditUnitDescription] = useState("");

  // Add topic state (per unit)
  const [topicDrafts, setTopicDrafts] = useState<
    Record<string, { title: string; description: string }>
  >({});

  // Edit topic state
  const [editingTopicId, setEditingTopicId] = useState<string | null>(null);
  const [editTopicTitle, setEditTopicTitle] = useState("");
  const [editTopicDescription, setEditTopicDescription] = useState("");

  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    listUnits(subjectId, controller.signal)
      .then(async (unitList) => {
        if (controller.signal.aborted) return;
        const entries = await Promise.all(
          unitList.map(async (unit) => {
            const topics = await listTopics(subjectId, unit.id, controller.signal);
            return [unit.id, topics] as const;
          }),
        );
        if (controller.signal.aborted) return;
        setUnits(unitList);
        setTopicsByUnit(Object.fromEntries(entries));
        setExpandedUnits((prev) => {
          const next: Record<string, boolean> = {};
          for (const u of unitList) {
            next[u.id] = prev[u.id] ?? true;
          }
          return next;
        });
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Failed to load syllabus",
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, [subjectId, attempt]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  };

  const toggleUnit = (unitId: string) => {
    setExpandedUnits((prev) => ({ ...prev, [unitId]: !prev[unitId] }));
  };

  const handleAddUnit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const title = newUnitTitle.trim();
    if (!title) {
      setUnitFormError("Unit title is required.");
      return;
    }

    setAddingUnit(true);
    setUnitFormError(null);
    setActionError(null);
    try {
      const created = await createUnit(subjectId, {
        title,
        description: newUnitDescription.trim() || null,
      });
      setUnits((prev) => [...prev, created]);
      setTopicsByUnit((prev) => ({ ...prev, [created.id]: [] }));
      setExpandedUnits((prev) => ({ ...prev, [created.id]: true }));
      setNewUnitTitle("");
      setNewUnitDescription("");
    } catch (err: unknown) {
      setUnitFormError(
        err instanceof Error ? err.message : "Failed to add unit",
      );
    } finally {
      setAddingUnit(false);
    }
  };

  const startEditUnit = (unit: Unit) => {
    setEditingUnitId(unit.id);
    setEditUnitTitle(unit.title);
    setEditUnitDescription(unit.description ?? "");
    setActionError(null);
  };

  const handleSaveUnit = async (
    event: FormEvent<HTMLFormElement>,
    unitId: string,
  ) => {
    event.preventDefault();
    const title = editUnitTitle.trim();
    if (!title) {
      setActionError("Unit title is required.");
      return;
    }

    setActionError(null);
    try {
      const updated = await updateUnit(subjectId, unitId, {
        title,
        description: editUnitDescription.trim() || null,
      });
      setUnits((prev) => prev.map((u) => (u.id === unitId ? updated : u)));
      setEditingUnitId(null);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to update unit",
      );
    }
  };

  const handleDeleteUnit = async (unit: Unit) => {
    const confirmed = window.confirm(
      `Delete unit "${unit.title}" and all its topics? This cannot be undone.`,
    );
    if (!confirmed) return;

    setActionError(null);
    try {
      await deleteUnit(subjectId, unit.id);
      setUnits((prev) => prev.filter((u) => u.id !== unit.id));
      setTopicsByUnit((prev) => {
        const next = { ...prev };
        delete next[unit.id];
        return next;
      });
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to delete unit",
      );
    }
  };

  const getDraft = (unitId: string) =>
    topicDrafts[unitId] ?? { title: "", description: "" };

  const handleAddTopic = async (
    event: FormEvent<HTMLFormElement>,
    unitId: string,
  ) => {
    event.preventDefault();
    const draft = getDraft(unitId);
    const title = draft.title.trim();
    if (!title) {
      setActionError("Topic title is required.");
      return;
    }

    setActionError(null);
    try {
      const created = await createTopic(subjectId, unitId, {
        title,
        description: draft.description.trim() || null,
      });
      setTopicsByUnit((prev) => ({
        ...prev,
        [unitId]: [...(prev[unitId] ?? []), created],
      }));
      setTopicDrafts((prev) => ({
        ...prev,
        [unitId]: { title: "", description: "" },
      }));
      setExpandedUnits((prev) => ({ ...prev, [unitId]: true }));
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to add topic",
      );
    }
  };

  const startEditTopic = (topic: Topic) => {
    setEditingTopicId(topic.id);
    setEditTopicTitle(topic.title);
    setEditTopicDescription(topic.description ?? "");
    setActionError(null);
  };

  const handleSaveTopic = async (
    event: FormEvent<HTMLFormElement>,
    unitId: string,
    topicId: string,
  ) => {
    event.preventDefault();
    const title = editTopicTitle.trim();
    if (!title) {
      setActionError("Topic title is required.");
      return;
    }

    setActionError(null);
    try {
      const updated = await updateTopic(subjectId, unitId, topicId, {
        title,
        description: editTopicDescription.trim() || null,
      });
      setTopicsByUnit((prev) => ({
        ...prev,
        [unitId]: (prev[unitId] ?? []).map((t) =>
          t.id === topicId ? updated : t,
        ),
      }));
      setEditingTopicId(null);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to update topic",
      );
    }
  };

  const handleDeleteTopic = async (unitId: string, topic: Topic) => {
    const confirmed = window.confirm(
      `Delete topic "${topic.title}"? This cannot be undone.`,
    );
    if (!confirmed) return;

    setActionError(null);
    try {
      await deleteTopic(subjectId, unitId, topic.id);
      setTopicsByUnit((prev) => ({
        ...prev,
        [unitId]: (prev[unitId] ?? []).filter((t) => t.id !== topic.id),
      }));
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to delete topic",
      );
    }
  };

  return (
    <section className="panel" aria-label="Syllabus">
      <div className="status-row">
        <h2 className="section-title">
          Syllabus ({units.length} {units.length === 1 ? "unit" : "units"})
        </h2>
        {error && (
          <button type="button" className="retry-button" onClick={handleRetry}>
            Retry
          </button>
        )}
      </div>

      <form className="subject-form" onSubmit={handleAddUnit}>
        <label className="form-field">
          <span className="form-label">New Unit Title *</span>
          <input
            type="text"
            className="form-input"
            value={newUnitTitle}
            onChange={(e) => setNewUnitTitle(e.target.value)}
            placeholder="e.g., Unit 1: Introduction"
            maxLength={200}
            required
          />
        </label>

        <label className="form-field">
          <span className="form-label">Unit Description (optional)</span>
          <input
            type="text"
            className="form-input"
            value={newUnitDescription}
            onChange={(e) => setNewUnitDescription(e.target.value)}
            placeholder="Short summary of this unit"
            maxLength={2000}
          />
        </label>

        {unitFormError && (
          <p className="status-detail status-detail--error" role="alert">
            {unitFormError}
          </p>
        )}

        <div>
          <button
            type="submit"
            className="primary-button"
            disabled={addingUnit}
          >
            {addingUnit ? "Adding..." : "Add Unit"}
          </button>
        </div>
      </form>

      {actionError && (
        <div className="notice-box notice-box--error" role="alert">
          {actionError}
        </div>
      )}

      {loading && <p className="body-text">Loading syllabus...</p>}

      {!loading && error && (
        <div className="notice-box notice-box--error" role="alert">
          <strong>Failed to load syllabus:</strong> {error}
        </div>
      )}

      {!loading && !error && units.length === 0 && (
        <p className="body-text">
          No units in this syllabus yet. Add a unit above to start organizing
          topics.
        </p>
      )}

      {!loading && !error && units.length > 0 && (
        <div className="unit-list">
          {units.map((unit, index) => {
            const topics = topicsByUnit[unit.id] ?? [];
            const isExpanded = expandedUnits[unit.id] ?? true;
            const draft = getDraft(unit.id);

            return (
              <div key={unit.id} className="unit-card">
                {editingUnitId === unit.id ? (
                  <form
                    className="subject-form inline-edit-form"
                    onSubmit={(e) => void handleSaveUnit(e, unit.id)}
                  >
                    <label className="form-field">
                      <span className="form-label">Unit Title *</span>
                      <input
                        type="text"
                        className="form-input"
                        value={editUnitTitle}
                        onChange={(e) => setEditUnitTitle(e.target.value)}
                        maxLength={200}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span className="form-label">Description (optional)</span>
                      <input
                        type="text"
                        className="form-input"
                        value={editUnitDescription}
                        onChange={(e) => setEditUnitDescription(e.target.value)}
                        maxLength={2000}
                      />
                    </label>
                    <div className="status-actions">
                      <button type="submit" className="primary-button">
                        Save Unit
                      </button>
                      <button
                        type="button"
                        className="retry-button"
                        onClick={() => setEditingUnitId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="status-row">
                    <div>
                      <button
                        type="button"
                        className="unit-toggle"
                        aria-expanded={isExpanded}
                        onClick={() => toggleUnit(unit.id)}
                      >
                        {isExpanded ? "▾" : "▸"} Unit {index + 1}: {unit.title}{" "}
                        <span className="topic-count">
                          ({topics.length}{" "}
                          {topics.length === 1 ? "topic" : "topics"})
                        </span>
                      </button>
                      {unit.description && (
                        <p className="unit-description">{unit.description}</p>
                      )}
                    </div>

                    <div className="status-actions">
                      <button
                        type="button"
                        className="retry-button"
                        onClick={() => startEditUnit(unit)}
                      >
                        Edit Unit
                      </button>
                      <button
                        type="button"
                        className="danger-button"
                        onClick={() => void handleDeleteUnit(unit)}
                      >
                        Delete Unit
                      </button>
                    </div>
                  </div>
                )}

                {isExpanded && (
                  <div className="unit-body">
                    {topics.length === 0 ? (
                      <p className="empty-topics">
                        No topics in this unit yet.
                      </p>
                    ) : (
                      <ul className="topic-list">
                        {topics.map((topic) => (
                          <li key={topic.id} className="topic-item">
                            {editingTopicId === topic.id ? (
                              <form
                                className="inline-topic-form"
                                onSubmit={(e) =>
                                  void handleSaveTopic(e, unit.id, topic.id)
                                }
                              >
                                <input
                                  type="text"
                                  className="form-input"
                                  aria-label="Edit topic title"
                                  value={editTopicTitle}
                                  onChange={(e) =>
                                    setEditTopicTitle(e.target.value)
                                  }
                                  maxLength={200}
                                  required
                                />
                                <input
                                  type="text"
                                  className="form-input"
                                  aria-label="Edit topic description"
                                  value={editTopicDescription}
                                  onChange={(e) =>
                                    setEditTopicDescription(e.target.value)
                                  }
                                  placeholder="Description (optional)"
                                  maxLength={2000}
                                />
                                <div className="status-actions">
                                  <button
                                    type="submit"
                                    className="primary-button"
                                  >
                                    Save
                                  </button>
                                  <button
                                    type="button"
                                    className="retry-button"
                                    onClick={() => setEditingTopicId(null)}
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </form>
                            ) : (
                              <div className="status-row">
                                <div>
                                  <span className="topic-title">
                                    {topic.title}
                                  </span>
                                  {topic.description && (
                                    <p className="topic-description">
                                      {topic.description}
                                    </p>
                                  )}
                                </div>
                                <div className="status-actions">
                                  <button
                                    type="button"
                                    className="retry-button"
                                    onClick={() => startEditTopic(topic)}
                                  >
                                    Edit Topic
                                  </button>
                                  <button
                                    type="button"
                                    className="danger-button"
                                    onClick={() =>
                                      void handleDeleteTopic(unit.id, topic)
                                    }
                                  >
                                    Delete Topic
                                  </button>
                                </div>
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}

                    <form
                      className="add-topic-form"
                      onSubmit={(e) => void handleAddTopic(e, unit.id)}
                    >
                      <input
                        type="text"
                        className="form-input"
                        placeholder="New topic title..."
                        aria-label={`New topic title for ${unit.title}`}
                        value={draft.title}
                        onChange={(e) =>
                          setTopicDrafts((prev) => ({
                            ...prev,
                            [unit.id]: { ...draft, title: e.target.value },
                          }))
                        }
                        maxLength={200}
                        required
                      />
                      <input
                        type="text"
                        className="form-input"
                        placeholder="Description (optional)"
                        aria-label={`New topic description for ${unit.title}`}
                        value={draft.description}
                        onChange={(e) =>
                          setTopicDrafts((prev) => ({
                            ...prev,
                            [unit.id]: {
                              ...draft,
                              description: e.target.value,
                            },
                          }))
                        }
                        maxLength={2000}
                      />
                      <button type="submit" className="retry-button">
                        Add Topic
                      </button>
                    </form>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
