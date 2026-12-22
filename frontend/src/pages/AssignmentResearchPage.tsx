import { type FormEvent, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import {
  addManualSource,
  addResearchNote,
  analyzeInstructions,
  ARTIFACT_TYPES,
  createResearchProject,
  deleteArtifact,
  deleteResearchProject,
  deleteResearchSource,
  generateArtifact,
  getResearchProject,
  getResearchStatus,
  listResearchProjects,
  PROJECT_TYPES,
  type ResearchArtifactType,
  type ResearchProjectDetail,
  type ResearchProjectSummary,
  type ResearchStatus,
  searchResearchSources,
  submitAssignmentReview,
  updateArtifact,
  updateRequirement,
} from "../api/research";
import { ArtifactEditor } from "../components/ArtifactEditor";
import { listSubjects, type Subject } from "../api/subjects";

type WorkspaceTab = "analysis" | "research" | "artifacts" | "review";

export function AssignmentResearchPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const paramSubjectId = searchParams.get("subjectId") ?? "";

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState(paramSubjectId);
  const [status, setStatus] = useState<ResearchStatus | null>(null);
  const [projects, setProjects] = useState<ResearchProjectSummary[]>([]);
  const [activeProject, setActiveProject] =
    useState<ResearchProjectDetail | null>(null);
  const [tab, setTab] = useState<WorkspaceTab>("analysis");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  // Create project form
  const [projTitle, setProjTitle] = useState("");
  const [projType, setProjType] = useState<string>(PROJECT_TYPES[0]);
  const [projDesc, setProjDesc] = useState("");

  // Instructions
  const [instructionsText, setInstructionsText] = useState("");

  // Research
  const [searchQuery, setSearchQuery] = useState("");
  const [includeExternal, setIncludeExternal] = useState(true);
  const [manualTitle, setManualTitle] = useState("");
  const [manualUrl, setManualUrl] = useState("");
  const [noteText, setNoteText] = useState("");

  // Artifact generator
  const [artifactType, setArtifactType] =
    useState<ResearchArtifactType>("report");
  const [citationStyle, setCitationStyle] = useState<"APA" | "IEEE">("APA");
  const [slideCount, setSlideCount] = useState(5);

  // Review
  const [reviewText, setReviewText] = useState("");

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
      getResearchStatus(selectedSubjectId, controller.signal),
      listResearchProjects(selectedSubjectId, controller.signal),
    ])
      .then(([st, projs]) => {
        setStatus(st);
        setProjects(projs);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : "Failed to load research data.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [selectedSubjectId, attempt]);

  const refreshActiveProject = async (projectId: string) => {
    const detail = await getResearchProject(selectedSubjectId, projectId);
    setActiveProject(detail);
    setInstructionsText(detail.instructions_text ?? "");
  };

  const handleCreateProject = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedSubjectId || !projTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createResearchProject(selectedSubjectId, {
        title: projTitle.trim(),
        project_type: projType,
        description: projDesc.trim() || null,
      });
      setActiveProject(created);
      setInstructionsText("");
      setProjTitle("");
      setProjDesc("");
      setTab("analysis");
      reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not create project.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenProject = async (p: ResearchProjectSummary) => {
    setError(null);
    setNotice(null);
    try {
      await refreshActiveProject(p.id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not open project.");
    }
  };

  const handleDeleteProject = async (p: ResearchProjectSummary) => {
    if (!window.confirm(`Delete project "${p.title}"?`)) return;
    try {
      await deleteResearchProject(selectedSubjectId, p.id);
      if (activeProject?.id === p.id) setActiveProject(null);
      reload();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not delete project.");
    }
  };

  const handleAnalyze = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject || !instructionsText.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await analyzeInstructions(
        selectedSubjectId,
        activeProject.id,
        instructionsText,
      );
      setActiveProject(updated);
      setNotice("Instructions analyzed and requirements extracted.");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Analysis failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject || !searchQuery.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await searchResearchSources(selectedSubjectId, activeProject.id, {
        query: searchQuery,
        include_internal: true,
        include_external: includeExternal,
      });
      setActiveProject(res.project);
      setNotice(
        `Added ${res.added_internal} internal source(s), ${res.added_external} external source(s).` +
          (res.external_notice ? ` Note: ${res.external_notice}` : ""),
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Research search failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddManualSource = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject || !manualTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await addManualSource(selectedSubjectId, activeProject.id, {
        title: manualTitle.trim(),
        url: manualUrl.trim() || undefined,
        source_type: "External",
      });
      setManualTitle("");
      setManualUrl("");
      await refreshActiveProject(activeProject.id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not add source.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject || !noteText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await addResearchNote(selectedSubjectId, activeProject.id, {
        content: noteText.trim(),
        note_type: "finding",
      });
      setNoteText("");
      await refreshActiveProject(activeProject.id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not save note.");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateArtifact = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await generateArtifact(selectedSubjectId, activeProject.id, {
        artifact_type: artifactType,
        citation_style: citationStyle,
        slide_count: artifactType === "presentation" ? slideCount : undefined,
      });
      await refreshActiveProject(activeProject.id);
      setNotice(`Generated ${artifactType}.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Artifact generation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProject || !reviewText.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await submitAssignmentReview(selectedSubjectId, activeProject.id, reviewText);
      await refreshActiveProject(activeProject.id);
      setNotice("Assignment review completed.");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Review failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <section className="panel">
        <div className="planner-header">
          <div>
            <h2 className="section-title">Assignment & Research</h2>
            <p className="body-text">
              Analyze assignment instructions, run subject-grounded research,
              generate reports & presentations (with PPTX export), and review
              completed work.
            </p>
          </div>
          <div className="exam-header-controls">
            <select
              aria-label="Select subject for Assignment & Research"
              value={selectedSubjectId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedSubjectId(nextId);
                setSearchParams(nextId ? { subjectId: nextId } : {});
                setActiveProject(null);
              }}
            >
              {subjects.length === 0 && <option value="">No subjects</option>}
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            {status && (
              <span
                className={`urgency-badge ${
                  status.ai_configured
                    ? "urgency-badge--completed"
                    : "urgency-badge--overdue"
                }`}
              >
                {status.ai_configured
                  ? `AI Ready (${status.ai_model})`
                  : "AI Not Configured"}
              </span>
            )}
          </div>
        </div>

        {status && !status.external_search_configured && (
          <div className="notice-box" style={{ marginTop: "0.75rem" }}>
            {status.external_search_message}
          </div>
        )}

        {error && (
          <div className="planner-inline-error">
            <span>{error}</span>
            <button type="button" className="btn-secondary" onClick={reload}>
              Retry
            </button>
          </div>
        )}
        {notice && (
          <div className="planner-feedback">
            <span>{notice}</span>
            <button
              type="button"
              className="btn-link"
              onClick={() => setNotice(null)}
            >
              Dismiss
            </button>
          </div>
        )}
      </section>

      {subjects.length === 0 && !loading && (
        <section className="panel">
          <p className="body-text">
            Create a subject in <strong>My Subjects</strong> before creating an
            assignment or research project.
          </p>
        </section>
      )}

      {/* --- Active Project Workspace --- */}
      {activeProject && (
        <section className="panel">
          <div className="planner-header">
            <div>
              <h3 className="section-title">{activeProject.title}</h3>
              <p className="planner-task-meta">
                {activeProject.project_type} · {activeProject.requirements.length}{" "}
                requirements · {activeProject.sources.length} sources ·{" "}
                {activeProject.artifacts.length} artifacts
              </p>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setActiveProject(null);
                reload();
              }}
            >
              Back to Projects
            </button>
          </div>

          <div className="planner-tabs" role="tablist">
            {(
              [
                ["analysis", "1. Instructions"],
                ["research", "2. Research & Sources"],
                ["artifacts", "3. Reports & Slides"],
                ["review", "4. Assignment Review"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                className={`planner-tab ${tab === key ? "planner-tab--active" : ""}`}
                onClick={() => setTab(key)}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === "analysis" && (
            <div className="planner-form">
              <form className="planner-form" onSubmit={handleAnalyze}>
                <label className="form-field">
                  <span>Assignment Instructions</span>
                  <textarea
                    rows={5}
                    value={instructionsText}
                    onChange={(e) => setInstructionsText(e.target.value)}
                    placeholder="Paste your assignment prompt, rubric, word limit, and deadline..."
                  />
                </label>
                <div className="form-actions">
                  <button type="submit" className="btn-primary" disabled={busy}>
                    {busy ? "Analyzing..." : "Analyze Instructions"}
                  </button>
                </div>
              </form>

              {activeProject.requirements.length > 0 && (
                <div className="exam-section">
                  <h4 className="section-heading">Extracted Requirements</h4>
                  <div className="planner-task-list">
                    {activeProject.requirements.map((req) => (
                      <div key={req.id} className="planner-summary-item">
                        <div>
                          <span className="planner-summary-title">
                            {req.requirement_text}
                          </span>
                          <span className="planner-summary-meta">
                            Category: {req.category}
                          </span>
                        </div>
                        <select
                          aria-label={`Status for ${req.requirement_text}`}
                          value={req.completion_status}
                          onChange={async (e) => {
                            await updateRequirement(
                              selectedSubjectId,
                              activeProject.id,
                              req.id,
                              { completion_status: e.target.value },
                            );
                            await refreshActiveProject(activeProject.id);
                          }}
                        >
                          <option value="pending">pending</option>
                          <option value="partial">partial</option>
                          <option value="satisfied">satisfied</option>
                        </select>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === "research" && (
            <div className="planner-form">
              <form className="planner-form" onSubmit={handleSearch}>
                <div className="planner-form-grid">
                  <label className="form-field">
                    <span>Research Query</span>
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="e.g., Round Robin CPU scheduling"
                    />
                  </label>
                  <label className="exam-check-label" style={{ alignSelf: "end" }}>
                    <input
                      type="checkbox"
                      checked={includeExternal}
                      onChange={(e) => setIncludeExternal(e.target.checked)}
                    />
                    <span>Include external search (if configured)</span>
                  </label>
                </div>
                <div className="form-actions">
                  <button type="submit" className="btn-primary" disabled={busy}>
                    {busy ? "Searching..." : "Search Sources"}
                  </button>
                </div>
              </form>

              <form className="planner-form" onSubmit={handleAddManualSource}>
                <h4 className="section-heading">Add External Source Manually</h4>
                <div className="planner-form-grid">
                  <input
                    type="text"
                    placeholder="Source title"
                    value={manualTitle}
                    onChange={(e) => setManualTitle(e.target.value)}
                  />
                  <input
                    type="url"
                    placeholder="https://..."
                    value={manualUrl}
                    onChange={(e) => setManualUrl(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn-secondary" disabled={busy}>
                  Add Source
                </button>
              </form>

              <div className="exam-section">
                <h4 className="section-heading">
                  Saved Sources ({activeProject.sources.length})
                </h4>
                {activeProject.sources.length === 0 ? (
                  <p className="status-detail">No sources saved yet.</p>
                ) : (
                  <div className="planner-task-list">
                    {activeProject.sources.map((s) => (
                      <div key={s.id} className="planner-summary-item">
                        <div>
                          <span className="planner-summary-title">{s.title}</span>
                          <span className="planner-summary-meta">
                            {s.source_type} · {s.verification_status}
                            {s.locator_label ? ` · ${s.locator_label}` : ""}
                            {s.url ? ` · ${s.url}` : ""}
                          </span>
                        </div>
                        <button
                          type="button"
                          className="btn-danger"
                          onClick={async () => {
                            await deleteResearchSource(
                              selectedSubjectId,
                              activeProject.id,
                              s.id,
                            );
                            await refreshActiveProject(activeProject.id);
                          }}
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <form className="planner-form" onSubmit={handleAddNote}>
                <h4 className="section-heading">Research Notes</h4>
                <textarea
                  rows={2}
                  placeholder="Record a finding or outline note..."
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                />
                <button type="submit" className="btn-secondary" disabled={busy}>
                  Save Note
                </button>
              </form>
              {activeProject.notes.length > 0 && (
                <ul>
                  {activeProject.notes.map((n) => (
                    <li key={n.id}>
                      <strong>[{n.note_type}]</strong> {n.content}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {tab === "artifacts" && (
            <div className="planner-form">
              <form className="planner-form" onSubmit={handleGenerateArtifact}>
                <div className="planner-form-grid">
                  <label className="form-field">
                    <span>Artifact Type</span>
                    <select
                      value={artifactType}
                      onChange={(e) =>
                        setArtifactType(e.target.value as ResearchArtifactType)
                      }
                    >
                      {ARTIFACT_TYPES.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </label>
                  {artifactType === "report" && (
                    <label className="form-field">
                      <span>Citation Style</span>
                      <select
                        value={citationStyle}
                        onChange={(e) =>
                          setCitationStyle(e.target.value as "APA" | "IEEE")
                        }
                      >
                        <option value="APA">APA</option>
                        <option value="IEEE">IEEE</option>
                      </select>
                    </label>
                  )}
                  {artifactType === "presentation" && (
                    <label className="form-field">
                      <span>Slide Count</span>
                      <input
                        type="number"
                        min={3}
                        max={15}
                        value={slideCount}
                        onChange={(e) => setSlideCount(Number(e.target.value))}
                      />
                    </label>
                  )}
                </div>
                <button type="submit" className="btn-primary" disabled={busy}>
                  {busy ? "Generating..." : `Generate ${artifactType}`}
                </button>
              </form>

              <div className="planner-task-list">
                {activeProject.artifacts.map((a) => (
                  <ArtifactEditor
                    key={`${a.id}-v${a.version}`}
                    subjectId={selectedSubjectId}
                    projectId={activeProject.id}
                    artifact={a}
                    onSave={async (nextTitle, nextContent) => {
                      await updateArtifact(
                        selectedSubjectId,
                        activeProject.id,
                        a.id,
                        { title: nextTitle, content: nextContent },
                      );
                      await refreshActiveProject(activeProject.id);
                      setNotice(`Saved "${nextTitle}".`);
                    }}
                    onDelete={async () => {
                      await deleteArtifact(
                        selectedSubjectId,
                        activeProject.id,
                        a.id,
                      );
                      await refreshActiveProject(activeProject.id);
                    }}
                  />
                ))}
              </div>
            </div>
          )}

          {tab === "review" && (
            <div className="planner-form">
              <form className="planner-form" onSubmit={handleReview}>
                <label className="form-field">
                  <span>Completed Assignment Draft</span>
                  <textarea
                    rows={6}
                    value={reviewText}
                    onChange={(e) => setReviewText(e.target.value)}
                    placeholder="Paste your completed draft to check against requirements..."
                  />
                </label>
                <button type="submit" className="btn-primary" disabled={busy}>
                  {busy ? "Reviewing..." : "Review Against Requirements"}
                </button>
              </form>

              {activeProject.reviews.map((rv) => (
                <article key={rv.id} className="exam-feedback-box">
                  <strong>
                    Word count (measured): {rv.word_count} words
                  </strong>
                  <p>{String(rv.review.overall_summary ?? "")}</p>
                  <p className="planner-task-meta">
                    {String(rv.review.disclaimer ?? "")}
                  </p>
                  {Array.isArray(rv.review.checklist) && (
                    <ul>
                      {(rv.review.checklist as Array<{ requirement: string; status: string; comment: string }>).map(
                        (item, idx) => (
                          <li key={idx}>
                            <strong>[{item.status}]</strong> {item.requirement} —{" "}
                            {item.comment}
                          </li>
                        ),
                      )}
                    </ul>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      )}

      {/* --- Dashboard & New Project --- */}
      {!activeProject && selectedSubjectId && (
        <>
          <section className="panel">
            <h3 className="section-title">New Assignment or Research Project</h3>
            <form className="planner-form" onSubmit={handleCreateProject}>
              <div className="planner-form-grid">
                <label className="form-field">
                  <span>Project Title *</span>
                  <input
                    type="text"
                    required
                    value={projTitle}
                    onChange={(e) => setProjTitle(e.target.value)}
                    placeholder="e.g., OS Scheduling Comparative Report"
                  />
                </label>
                <label className="form-field">
                  <span>Project Type</span>
                  <select
                    value={projType}
                    onChange={(e) => setProjType(e.target.value)}
                  >
                    {PROJECT_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="form-field">
                <span>Description (optional)</span>
                <input
                  type="text"
                  value={projDesc}
                  onChange={(e) => setProjDesc(e.target.value)}
                  placeholder="Brief scope or goal..."
                />
              </label>
              <button type="submit" className="btn-primary" disabled={busy}>
                Create Project
              </button>
            </form>
          </section>

          <section className="panel">
            <h3 className="section-title">Saved Projects</h3>
            {projects.length === 0 ? (
              <p className="status-detail">
                No assignment or research projects yet for this subject.
              </p>
            ) : (
              <div className="planner-task-list">
                {projects.map((p) => (
                  <div key={p.id} className="planner-summary-item">
                    <div>
                      <span className="planner-summary-title">{p.title}</span>
                      <span className="planner-summary-meta">
                        {p.project_type} · {p.requirement_count} reqs ·{" "}
                        {p.source_count} sources · {p.artifact_count} artifacts
                      </span>
                    </div>
                    <div className="form-actions">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => handleOpenProject(p)}
                      >
                        Open
                      </button>
                      <button
                        type="button"
                        className="btn-danger"
                        onClick={() => handleDeleteProject(p)}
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
