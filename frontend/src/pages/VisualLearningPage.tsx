import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { listSubjects, type Subject } from "../api/subjects";
import { listTopics, listUnits, type Topic, type Unit } from "../api/syllabus";
import {
  createLearningResource,
  deleteLearningResource,
  type FlashcardReviewStatus,
  getLearningResource,
  getLearningStatus,
  type LearningComplexity,
  type LearningResourceResponse,
  type LearningResourceSummary,
  type LearningResourceType,
  type LearningStatus,
  listLearningResources,
  updateFlashcardProgress,
} from "../api/visualLearning";
import { DiagramViewer } from "../components/DiagramViewer";
import { FlashcardViewer } from "../components/FlashcardViewer";
import { MindMapViewer } from "../components/MindMapViewer";

interface UnitWithTopics extends Unit {
  topics: Topic[];
}

const FORMAT_LABELS: Record<LearningResourceType, string> = {
  concept_explanation: "Concept Explanation",
  flowchart: "Flowchart",
  concept_diagram: "Concept Diagram",
  mind_map: "Mind Map",
  flashcards: "Flashcards",
};

export function VisualLearningPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const paramSubjectId = searchParams.get("subjectId") ?? "";

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState(paramSubjectId);
  const [units, setUnits] = useState<UnitWithTopics[]>([]);
  const [aiStatus, setAiStatus] = useState<LearningStatus | null>(null);
  const [resources, setResources] = useState<LearningResourceSummary[]>([]);
  const [filterType, setFilterType] = useState("");
  const [activeResource, setActiveResource] =
    useState<LearningResourceResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  // Generator form
  const [resourceType, setResourceType] = useState<LearningResourceType>(
    "concept_explanation",
  );
  const [complexity, setComplexity] = useState<LearningComplexity>("standard");
  const [unitId, setUnitId] = useState("");
  const [topicId, setTopicId] = useState("");
  const [cardCount, setCardCount] = useState(6);

  const reload = useCallback(() => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    listSubjects(controller.signal)
      .then((res) => {
        setSubjects(res.items);
        if (!selectedSubjectId && res.items.length > 0) {
          setSelectedSubjectId(res.items[0].id);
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
  }, [attempt, selectedSubjectId]);

  useEffect(() => {
    if (!selectedSubjectId) return;
    const controller = new AbortController();
    Promise.all([
      listUnits(selectedSubjectId, controller.signal).then(async (unitItems) =>
        Promise.all(
          unitItems.map(async (u) => ({
            ...u,
            topics: await listTopics(selectedSubjectId, u.id, controller.signal),
          })),
        ),
      ),
      getLearningStatus(selectedSubjectId, controller.signal),
      listLearningResources(selectedSubjectId, filterType || undefined, controller.signal),
    ])
      .then(([uData, stData, rData]) => {
        setUnits(uData);
        setAiStatus(stData);
        setResources(rData);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            err instanceof Error
              ? err.message
              : "Failed to load Visual Learning data.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selectedSubjectId, filterType, attempt]);

  const availableTopics = useMemo(() => {
    const unit = units.find((u) => u.id === unitId);
    return unit ? unit.topics : units.flatMap((u) => u.topics);
  }, [units, unitId]);

  const handleGenerate = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedSubjectId) return;
    setGenerating(true);
    setError(null);
    try {
      const created = await createLearningResource(selectedSubjectId, {
        resource_type: resourceType,
        complexity,
        unit_id: unitId || null,
        topic_id: topicId || null,
        card_count: resourceType === "flashcards" ? cardCount : undefined,
      });
      setActiveResource(created);
      reload();
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Could not generate resource.",
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleOpenResource = async (summary: LearningResourceSummary) => {
    setError(null);
    try {
      const full = await getLearningResource(selectedSubjectId, summary.id);
      setActiveResource(full);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not open resource.");
    }
  };

  const handleDelete = async (summary: LearningResourceSummary) => {
    if (!window.confirm(`Delete "${summary.title}"?`)) return;
    try {
      await deleteLearningResource(selectedSubjectId, summary.id);
      if (activeResource?.id === summary.id) setActiveResource(null);
      reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete resource.");
    }
  };

  const handleFlashcardProgress = async (
    cardId: string,
    status: FlashcardReviewStatus,
  ) => {
    if (!activeResource) return;
    const updated = await updateFlashcardProgress(
      selectedSubjectId,
      activeResource.id,
      cardId,
      status,
    );
    setActiveResource((prev) =>
      prev
        ? {
            ...prev,
            flashcard_progress: {
              ...prev.flashcard_progress,
              [cardId]: updated,
            },
          }
        : prev,
    );
  };

  const renderExplanation = (content: Record<string, unknown>) => {
    const str = (k: string) => (typeof content[k] === "string" ? (content[k] as string) : "");
    const arr = (k: string) => (Array.isArray(content[k]) ? (content[k] as string[]) : []);
    const defs = Array.isArray(content.definitions)
      ? (content.definitions as Array<{ term: string; definition: string }>)
      : [];

    return (
      <div className="vl-explanation">
        {str("summary") && (
          <div>
            <h4>Summary</h4>
            <p className="body-text">{str("summary")}</p>
          </div>
        )}
        {str("simple_explanation") && (
          <div>
            <h4>Simple Explanation</h4>
            <p className="body-text">{str("simple_explanation")}</p>
          </div>
        )}
        {arr("step_by_step").length > 0 && (
          <div>
            <h4>Step-by-Step</h4>
            <ol>
              {arr("step_by_step").map((step, i) => (
                <li key={i}>{step}</li>
              ))}
            </ol>
          </div>
        )}
        {str("detailed_explanation") && (
          <div>
            <h4>Detailed Explanation</h4>
            <p className="body-text">{str("detailed_explanation")}</p>
          </div>
        )}
        {defs.length > 0 && (
          <div>
            <h4>Important Definitions</h4>
            <ul>
              {defs.map((d, i) => (
                <li key={i}>
                  <strong>{d.term}:</strong> {d.definition}
                </li>
              ))}
            </ul>
          </div>
        )}
        {arr("examples").length > 0 && (
          <div>
            <h4>Examples</h4>
            <ul>
              {arr("examples").map((ex, i) => (
                <li key={i}>{ex}</li>
              ))}
            </ul>
          </div>
        )}
        {arr("key_takeaways").length > 0 && (
          <div>
            <h4>Key Takeaways</h4>
            <ul>
              {arr("key_takeaways").map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
          </div>
        )}
        {arr("misconceptions").length > 0 && (
          <div>
            <h4>Common Misconceptions</h4>
            <ul>
              {arr("misconceptions").map((m, i) => (
                <li key={i}>{m}</li>
              ))}
            </ul>
          </div>
        )}
        {str("supplementary_notes") && (
          <div className="notice-box">
            <strong>Supplementary (general knowledge):</strong>{" "}
            {str("supplementary_notes")}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="page">
      <section className="panel">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Visual Learning</h2>
            <p className="body-text">
              Transform your subject notes into concept explanations, flowcharts,
              concept diagrams, mind maps, and flashcards.
            </p>
          </div>
          <div className="exam-header-controls">
            <select
              aria-label="Select subject for Visual Learning"
              value={selectedSubjectId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedSubjectId(nextId);
                setSearchParams(nextId ? { subjectId: nextId } : {});
                setActiveResource(null);
                setUnitId("");
                setTopicId("");
              }}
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
            <button type="button" className="btn-secondary" onClick={reload}>
              Retry
            </button>
          </div>
        )}
      </section>

      {subjects.length === 0 && !loading && (
        <section className="panel">
          <p className="body-text">
            Create a subject in <strong>My Subjects</strong> before using Visual
            Learning.
          </p>
        </section>
      )}

      {/* --- Active Resource Viewer --- */}
      {activeResource && (
        <section className="panel">
          <div className="planner-header">
            <div>
              <h3 className="section-title">{activeResource.title}</h3>
              <p className="planner-task-meta">
                {FORMAT_LABELS[activeResource.resource_type]} ·{" "}
                {activeResource.scope_label} ·{" "}
                {activeResource.grounding_type === "material_grounded"
                  ? "Material-grounded"
                  : "Supplementary"}
              </p>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setActiveResource(null)}
            >
              Back to Resources
            </button>
          </div>

          {activeResource.material_notice && (
            <div className="notice-box">{activeResource.material_notice}</div>
          )}

          <div className="exam-section">
            {activeResource.resource_type === "concept_explanation" &&
              renderExplanation(activeResource.content)}
            {(activeResource.resource_type === "flowchart" ||
              activeResource.resource_type === "concept_diagram") && (
              <DiagramViewer
                kind={activeResource.resource_type}
                content={activeResource.content}
              />
            )}
            {activeResource.resource_type === "mind_map" && (
              <MindMapViewer content={activeResource.content} />
            )}
            {activeResource.resource_type === "flashcards" && (
              <FlashcardViewer
                key={activeResource.id}
                content={activeResource.content}
                progress={activeResource.flashcard_progress}
                onUpdateProgress={handleFlashcardProgress}
              />
            )}
          </div>

          {activeResource.source_references.length > 0 && (
            <div className="vl-sources">
              <strong>Source References:</strong>{" "}
              {activeResource.source_references
                .map((r) =>
                  r.locator_label
                    ? `${r.document_title} (${r.locator_label})`
                    : r.document_title,
                )
                .join(", ")}
            </div>
          )}
        </section>
      )}

      {/* --- Generator & Library --- */}
      {!activeResource && selectedSubjectId && (
        <>
          <section className="panel">
            <h3 className="section-title">Generate Learning Resource</h3>
            <form className="planner-form" onSubmit={handleGenerate}>
              <div className="planner-form-grid">
                <label className="form-field">
                  <span>Format</span>
                  <select
                    value={resourceType}
                    onChange={(e) =>
                      setResourceType(e.target.value as LearningResourceType)
                    }
                  >
                    {Object.entries(FORMAT_LABELS).map(([val, label]) => (
                      <option key={val} value={val}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="form-field">
                  <span>Complexity</span>
                  <select
                    value={complexity}
                    onChange={(e) =>
                      setComplexity(e.target.value as LearningComplexity)
                    }
                  >
                    <option value="simple">Simple</option>
                    <option value="standard">Standard</option>
                    <option value="detailed">Detailed</option>
                  </select>
                </label>

                <label className="form-field">
                  <span>Unit (optional)</span>
                  <select
                    value={unitId}
                    onChange={(e) => {
                      setUnitId(e.target.value);
                      setTopicId("");
                    }}
                  >
                    <option value="">All units / full subject</option>
                    {units.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.title}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="form-field">
                  <span>Topic (optional)</span>
                  <select
                    value={topicId}
                    onChange={(e) => setTopicId(e.target.value)}
                  >
                    <option value="">Entire unit / subject</option>
                    {availableTopics.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.title}
                      </option>
                    ))}
                  </select>
                </label>

                {resourceType === "flashcards" && (
                  <label className="form-field">
                    <span>Number of Flashcards</span>
                    <input
                      type="number"
                      min={2}
                      max={20}
                      value={cardCount}
                      onChange={(e) => setCardCount(Number(e.target.value))}
                    />
                  </label>
                )}
              </div>

              <div className="form-actions">
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={generating}
                >
                  {generating
                    ? "Generating..."
                    : `Generate ${FORMAT_LABELS[resourceType]}`}
                </button>
              </div>
            </form>
          </section>

          <section className="panel">
            <div className="planner-header">
              <h3 className="section-title">Saved Learning Resources</h3>
              <select
                aria-label="Filter resources by format"
                value={filterType}
                onChange={(e) => setFilterType(e.target.value)}
              >
                <option value="">All formats</option>
                {Object.entries(FORMAT_LABELS).map(([val, label]) => (
                  <option key={val} value={val}>
                    {label}
                  </option>
                ))}
              </select>
            </div>

            {resources.length === 0 ? (
              <p className="status-detail">
                No visual learning resources generated yet for this subject.
              </p>
            ) : (
              <div className="planner-task-list">
                {resources.map((r) => (
                  <div key={r.id} className="planner-summary-item">
                    <div>
                      <span className="planner-summary-title">{r.title}</span>
                      <span className="planner-summary-meta">
                        {FORMAT_LABELS[r.resource_type]} · {r.scope_label} ·{" "}
                        {r.grounding_type === "material_grounded"
                          ? `${r.source_count} source(s)`
                          : "Supplementary"}
                        {r.card_count !== null ? ` · ${r.card_count} cards` : ""}
                      </span>
                    </div>
                    <div className="form-actions">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleOpenResource(r)}
                      >
                        Open
                      </button>
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => handleDelete(r)}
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
