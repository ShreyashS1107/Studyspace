import { type FormEvent, useEffect, useState } from "react";
import {
  deleteDocument,
  DOCUMENT_CATEGORIES,
  type DocumentCategory,
  getDocumentDownloadUrl,
  listDocuments,
  type SubjectDocument,
  updateDocument,
  uploadDocument,
} from "../api/documents";
import { triggerExtraction } from "../api/extraction";
import { generateDocumentChunks } from "../api/search";
import {
  listTopics,
  listUnits,
  type Topic,
  type Unit,
} from "../api/syllabus";
import { ExtractedContentPreview } from "./ExtractedContentPreview";

const EXTRACTION_LABELS: Record<SubjectDocument["extraction_status"], string> = {
  pending: "Pending",
  processing: "Processing",
  completed: "Text extracted",
  partial: "Partially extracted",
  failed: "Extraction failed",
};

interface DocumentLibrarySectionProps {
  subjectId: string;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DocumentLibrarySection({
  subjectId,
}: DocumentLibrarySectionProps) {
  const [documents, setDocuments] = useState<SubjectDocument[]>([]);
  const [total, setTotal] = useState(0);
  const [units, setUnits] = useState<Unit[]>([]);
  const [topicsByUnit, setTopicsByUnit] = useState<Record<string, Topic[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  // Filters
  const [filterCategory, setFilterCategory] = useState("");
  const [filterUnitId, setFilterUnitId] = useState("");
  const [filterTopicId, setFilterTopicId] = useState("");

  // Upload form
  const [file, setFile] = useState<File | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<DocumentCategory>("Notes");
  const [description, setDescription] = useState("");
  const [unitId, setUnitId] = useState("");
  const [topicId, setTopicId] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  // Edit metadata state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editCategory, setEditCategory] = useState<DocumentCategory>("Notes");
  const [editDescription, setEditDescription] = useState("");
  const [editUnitId, setEditUnitId] = useState("");
  const [editTopicId, setEditTopicId] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Extraction & indexing state
  const [extractingId, setExtractingId] = useState<string | null>(null);
  const [chunkingId, setChunkingId] = useState<string | null>(null);
  const [chunkNotice, setChunkNotice] = useState<string | null>(null);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [previewRefreshKey, setPreviewRefreshKey] = useState(0);

  // Load units + topics for associations & labels
  useEffect(() => {
    const controller = new AbortController();

    listUnits(subjectId, controller.signal)
      .then(async (unitList) => {
        if (controller.signal.aborted) return;
        const entries = await Promise.all(
          unitList.map(async (u) => {
            const topics = await listTopics(subjectId, u.id, controller.signal);
            return [u.id, topics] as const;
          }),
        );
        if (controller.signal.aborted) return;
        setUnits(unitList);
        setTopicsByUnit(Object.fromEntries(entries));
      })
      .catch(() => {
        // Document loading error banner covers backend unavailability.
      });

    return () => controller.abort();
  }, [subjectId, attempt]);

  // Load documents with filters
  useEffect(() => {
    const controller = new AbortController();

    listDocuments(
      subjectId,
      {
        category: filterCategory || undefined,
        unit_id: filterUnitId || undefined,
        topic_id: filterTopicId || undefined,
      },
      controller.signal,
    )
      .then((data) => {
        if (controller.signal.aborted) return;
        setDocuments(data.items);
        setTotal(data.total);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Failed to load documents",
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, [subjectId, filterCategory, filterUnitId, filterTopicId, attempt]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setAttempt((n) => n + 1);
  };

  const getUnitTitle = (id: string | null) =>
    id ? (units.find((u) => u.id === id)?.title ?? "Unknown unit") : null;

  const getTopicTitle = (uId: string | null, tId: string | null) => {
    if (!uId || !tId) return null;
    return (
      (topicsByUnit[uId] ?? []).find((t) => t.id === tId)?.title ??
      "Unknown topic"
    );
  };

  const handleUpload = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file) {
      setUploadError("Please select a file to upload.");
      return;
    }
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setUploadError("Document title is required.");
      return;
    }

    setUploading(true);
    setUploadError(null);
    setUploadSuccess(null);
    try {
      const created = await uploadDocument(subjectId, {
        file,
        title: trimmedTitle,
        category,
        description,
        unit_id: unitId || undefined,
        topic_id: topicId || undefined,
      });
      setUploadSuccess(`Uploaded "${created.title}".`);
      setFile(null);
      setFileInputKey((k) => k + 1);
      setTitle("");
      setDescription("");
      setUnitId("");
      setTopicId("");
      setAttempt((n) => n + 1);
    } catch (err: unknown) {
      setUploadError(
        err instanceof Error ? err.message : "Failed to upload document",
      );
    } finally {
      setUploading(false);
    }
  };

  const startEdit = (doc: SubjectDocument) => {
    setEditingId(doc.id);
    setEditTitle(doc.title);
    setEditCategory(doc.category);
    setEditDescription(doc.description ?? "");
    setEditUnitId(doc.unit_id ?? "");
    setEditTopicId(doc.topic_id ?? "");
    setActionError(null);
  };

  const handleSaveEdit = async (
    event: FormEvent<HTMLFormElement>,
    docId: string,
  ) => {
    event.preventDefault();
    const trimmedTitle = editTitle.trim();
    if (!trimmedTitle) {
      setActionError("Document title is required.");
      return;
    }

    setSavingEdit(true);
    setActionError(null);
    try {
      const updated = await updateDocument(subjectId, docId, {
        title: trimmedTitle,
        category: editCategory,
        description: editDescription.trim() || null,
        unit_id: editUnitId || null,
        topic_id: editUnitId ? editTopicId || null : null,
      });
      setDocuments((prev) => prev.map((d) => (d.id === docId ? updated : d)));
      setEditingId(null);
      setAttempt((n) => n + 1);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to update document",
      );
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (doc: SubjectDocument) => {
    const confirmed = window.confirm(
      `Delete "${doc.title}" (${doc.original_filename})? This removes both metadata and the stored file.`,
    );
    if (!confirmed) return;

    setActionError(null);
    try {
      await deleteDocument(subjectId, doc.id);
      if (previewDocId === doc.id) {
        setPreviewDocId(null);
      }
      setAttempt((n) => n + 1);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to delete document",
      );
    }
  };

  const handleExtract = async (doc: SubjectDocument) => {
    setExtractingId(doc.id);
    setActionError(null);
    try {
      await triggerExtraction(subjectId, doc.id);
      setAttempt((n) => n + 1);
      setPreviewRefreshKey((k) => k + 1);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to extract document text",
      );
    } finally {
      setExtractingId(null);
    }
  };

  const handleGenerateChunks = async (doc: SubjectDocument) => {
    setChunkingId(doc.id);
    setActionError(null);
    setChunkNotice(null);
    try {
      const stats = await generateDocumentChunks(subjectId, doc.id);
      setChunkNotice(
        `Indexed "${doc.title}": ${stats.chunks_generated} chunk(s) from ${stats.total_segments} segment(s).`,
      );
      setAttempt((n) => n + 1);
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to generate chunks",
      );
    } finally {
      setChunkingId(null);
    }
  };

  const uploadTopics = unitId ? (topicsByUnit[unitId] ?? []) : [];
  const filterTopics = filterUnitId ? (topicsByUnit[filterUnitId] ?? []) : [];
  const editTopics = editUnitId ? (topicsByUnit[editUnitId] ?? []) : [];

  return (
    <section className="panel" aria-label="Document Library">
      <div className="status-row">
        <h2 className="section-title">Document Library ({total})</h2>
        {error && (
          <button type="button" className="retry-button" onClick={handleRetry}>
            Retry
          </button>
        )}
      </div>

      <form className="subject-form doc-upload-form" onSubmit={handleUpload}>
        <label className="form-field">
          <span className="form-label">File * (PDF, DOCX, PPTX, TXT — max 25 MB)</span>
          <input
            key={fileInputKey}
            type="file"
            className="form-input"
            accept=".pdf,.docx,.pptx,.txt"
            onChange={(e) => {
              const selected = e.target.files?.[0] ?? null;
              setFile(selected);
              if (selected && !title.trim()) {
                setTitle(selected.name.replace(/\.[^.]+$/, ""));
              }
            }}
            required
          />
        </label>

        <div className="doc-form-grid">
          <label className="form-field">
            <span className="form-label">Display Title *</span>
            <input
              type="text"
              className="form-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Operating Systems Syllabus"
              maxLength={200}
              required
            />
          </label>

          <label className="form-field">
            <span className="form-label">Category *</span>
            <select
              className="form-input"
              value={category}
              onChange={(e) => setCategory(e.target.value as DocumentCategory)}
            >
              {DOCUMENT_CATEGORIES.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </label>

          <label className="form-field">
            <span className="form-label">Unit (optional)</span>
            <select
              className="form-input"
              value={unitId}
              onChange={(e) => {
                setUnitId(e.target.value);
                setTopicId("");
              }}
            >
              <option value="">Subject level (no unit)</option>
              {units.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.title}
                </option>
              ))}
            </select>
          </label>

          <label className="form-field">
            <span className="form-label">Topic (optional)</span>
            <select
              className="form-input"
              value={topicId}
              onChange={(e) => setTopicId(e.target.value)}
              disabled={!unitId}
            >
              <option value="">No specific topic</option>
              {uploadTopics.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </select>
          </label>
        </div>

        <label className="form-field">
          <span className="form-label">Description (optional)</span>
          <input
            type="text"
            className="form-input"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Brief note about this document"
            maxLength={2000}
          />
        </label>

        {uploadError && (
          <p className="status-detail status-detail--error" role="alert">
            Upload failed: {uploadError}
          </p>
        )}
        {uploadSuccess && (
          <p className="status-detail status-detail--success" role="status">
            {uploadSuccess}
          </p>
        )}

        <div>
          <button type="submit" className="primary-button" disabled={uploading}>
            {uploading ? "Uploading..." : "Upload Document"}
          </button>
        </div>
      </form>

      <div className="doc-filters" aria-label="Filter documents">
        <select
          className="form-input"
          aria-label="Filter by category"
          value={filterCategory}
          onChange={(e) => setFilterCategory(e.target.value)}
        >
          <option value="">All Categories</option>
          {DOCUMENT_CATEGORIES.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>

        <select
          className="form-input"
          aria-label="Filter by unit"
          value={filterUnitId}
          onChange={(e) => {
            setFilterUnitId(e.target.value);
            setFilterTopicId("");
          }}
        >
          <option value="">All Units</option>
          {units.map((u) => (
            <option key={u.id} value={u.id}>
              {u.title}
            </option>
          ))}
        </select>

        <select
          className="form-input"
          aria-label="Filter by topic"
          value={filterTopicId}
          onChange={(e) => setFilterTopicId(e.target.value)}
          disabled={!filterUnitId}
        >
          <option value="">All Topics</option>
          {filterTopics.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title}
            </option>
          ))}
        </select>
      </div>

      {actionError && (
        <div className="notice-box notice-box--error" role="alert">
          {actionError}
        </div>
      )}
      {chunkNotice && (
        <p className="status-detail status-detail--success" role="status">
          {chunkNotice}
        </p>
      )}

      {loading && <p className="body-text">Loading documents...</p>}

      {!loading && error && (
        <div className="notice-box notice-box--error" role="alert">
          <strong>Failed to load documents:</strong> {error}
        </div>
      )}

      {!loading && !error && documents.length === 0 && (
        <p className="body-text">
          No documents match the current filters. Upload a file above to add it
          to this subject's library.
        </p>
      )}

      {!loading && !error && documents.length > 0 && (
        <ul className="doc-list">
          {documents.map((doc) => {
            const unitLabel = getUnitTitle(doc.unit_id);
            const topicLabel = getTopicTitle(doc.unit_id, doc.topic_id);

            return (
              <li key={doc.id} className="doc-item">
                {editingId === doc.id ? (
                  <form
                    className="subject-form inline-edit-form"
                    onSubmit={(e) => void handleSaveEdit(e, doc.id)}
                  >
                    <div className="doc-form-grid">
                      <label className="form-field">
                        <span className="form-label">Title *</span>
                        <input
                          type="text"
                          className="form-input"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          maxLength={200}
                          required
                        />
                      </label>
                      <label className="form-field">
                        <span className="form-label">Category *</span>
                        <select
                          className="form-input"
                          value={editCategory}
                          onChange={(e) =>
                            setEditCategory(e.target.value as DocumentCategory)
                          }
                        >
                          {DOCUMENT_CATEGORIES.map((cat) => (
                            <option key={cat} value={cat}>
                              {cat}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        <span className="form-label">Unit</span>
                        <select
                          className="form-input"
                          value={editUnitId}
                          onChange={(e) => {
                            setEditUnitId(e.target.value);
                            setEditTopicId("");
                          }}
                        >
                          <option value="">Subject level (no unit)</option>
                          {units.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.title}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        <span className="form-label">Topic</span>
                        <select
                          className="form-input"
                          value={editTopicId}
                          onChange={(e) => setEditTopicId(e.target.value)}
                          disabled={!editUnitId}
                        >
                          <option value="">No specific topic</option>
                          {editTopics.map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.title}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <label className="form-field">
                      <span className="form-label">Description</span>
                      <input
                        type="text"
                        className="form-input"
                        value={editDescription}
                        onChange={(e) => setEditDescription(e.target.value)}
                        maxLength={2000}
                      />
                    </label>
                    <div className="status-actions">
                      <button
                        type="submit"
                        className="primary-button"
                        disabled={savingEdit}
                      >
                        {savingEdit ? "Saving..." : "Save Document"}
                      </button>
                      <button
                        type="button"
                        className="retry-button"
                        onClick={() => setEditingId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="status-row">
                      <div>
                        <div className="doc-title-row">
                          <strong className="doc-title">{doc.title}</strong>
                          <span className="placeholder-tag">{doc.category}</span>
                          <span
                            className={`extract-badge extract-badge--${doc.extraction_status}`}
                          >
                            {EXTRACTION_LABELS[doc.extraction_status]}
                          </span>
                        </div>
                        <p className="doc-meta">
                          {doc.original_filename} ·{" "}
                          {doc.file_extension.toUpperCase().replace(".", "")} ·{" "}
                          {formatBytes(doc.file_size)} ·{" "}
                          {new Date(doc.created_at).toLocaleDateString()}
                        </p>
                        {(unitLabel || topicLabel) && (
                          <p className="doc-meta">
                            Linked: {unitLabel}
                            {topicLabel ? ` → ${topicLabel}` : ""}
                          </p>
                        )}
                        {doc.description && (
                          <p className="topic-description">{doc.description}</p>
                        )}
                      </div>

                      <div className="status-actions doc-actions">
                        <button
                          type="button"
                          className="retry-button"
                          onClick={() =>
                            setPreviewDocId((prev) =>
                              prev === doc.id ? null : doc.id,
                            )
                          }
                        >
                          {previewDocId === doc.id ? "Hide Text" : "View Text"}
                        </button>
                        <button
                          type="button"
                          className="retry-button"
                          disabled={extractingId === doc.id}
                          onClick={() => void handleExtract(doc)}
                        >
                          {extractingId === doc.id
                            ? "Extracting..."
                            : doc.extraction_status === "failed"
                              ? "Retry Extraction"
                              : "Extract Text"}
                        </button>
                        {(doc.extraction_status === "completed" ||
                          doc.extraction_status === "partial") && (
                          <button
                            type="button"
                            className="retry-button"
                            disabled={chunkingId === doc.id}
                            onClick={() => void handleGenerateChunks(doc)}
                          >
                            {chunkingId === doc.id
                              ? "Indexing..."
                              : "Re-index Chunks"}
                          </button>
                        )}
                        {doc.file_extension === ".pdf" && (
                          <a
                            className="retry-button"
                            href={getDocumentDownloadUrl(
                              subjectId,
                              doc.id,
                              true,
                            )}
                            target="_blank"
                            rel="noreferrer"
                          >
                            Preview
                          </a>
                        )}
                        <a
                          className="retry-button"
                          href={getDocumentDownloadUrl(subjectId, doc.id)}
                          download={doc.original_filename}
                        >
                          Download
                        </a>
                        <button
                          type="button"
                          className="retry-button"
                          onClick={() => startEdit(doc)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="danger-button"
                          onClick={() => void handleDelete(doc)}
                        >
                          Delete
                        </button>
                      </div>
                    </div>
                    {previewDocId === doc.id && (
                      <ExtractedContentPreview
                        subjectId={subjectId}
                        documentId={doc.id}
                        documentTitle={doc.title}
                        refreshKey={previewRefreshKey}
                        extracting={extractingId === doc.id}
                        onRetry={() => void handleExtract(doc)}
                        onClose={() => setPreviewDocId(null)}
                      />
                    )}
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
