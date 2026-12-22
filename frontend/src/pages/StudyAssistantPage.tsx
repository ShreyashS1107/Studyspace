import { type FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  type AssistantStatusResponse,
  type Conversation,
  type ConversationMessage,
  createConversation,
  deleteConversation,
  getAssistantStatus,
  getConversationDetail,
  listConversations,
  sendConversationMessage,
} from "../api/assistant";
import { listSubjects, type Subject } from "../api/subjects";
import { ExtractedContentPreview } from "../components/ExtractedContentPreview";

export function StudyAssistantPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const paramSubjectId = searchParams.get("subjectId") ?? "";

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState(paramSubjectId);
  const [loadingSubjects, setLoadingSubjects] = useState(true);
  const [subjectsError, setSubjectsError] = useState<string | null>(null);

  const [providerStatus, setProviderStatus] =
    useState<AssistantStatusResponse | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [newTitle, setNewTitle] = useState("");
  const [creatingConv, setCreatingConv] = useState(false);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [previewDoc, setPreviewDoc] = useState<{
    id: string;
    title: string;
  } | null>(null);

  // Load subjects
  useEffect(() => {
    const controller = new AbortController();
    listSubjects(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setSubjects(data.items);
        if (data.items.length > 0) {
          setSelectedSubjectId((prev) => prev || data.items[0].id);
        }
        setSubjectsError(null);
        setLoadingSubjects(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setSubjectsError(
          err instanceof Error ? err.message : "Failed to load subjects",
        );
        setLoadingSubjects(false);
      });
    return () => controller.abort();
  }, []);

  // Load provider status + conversations whenever subject changes
  useEffect(() => {
    if (!selectedSubjectId) return;
    const controller = new AbortController();

    getAssistantStatus(selectedSubjectId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setProviderStatus(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setProviderStatus(null);
      });

    listConversations(selectedSubjectId, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return;
        setConversations(items);
        setActiveConvId(items.length > 0 ? items[0].id : null);
        setMessages([]);
        setPreviewDoc(null);
        setError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Failed to load conversations",
        );
      });

    return () => controller.abort();
  }, [selectedSubjectId]);

  // Load messages when active conversation changes
  useEffect(() => {
    if (!selectedSubjectId || !activeConvId) {
      return;
    }
    const controller = new AbortController();
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) setLoadingMessages(true);
    });

    getConversationDetail(selectedSubjectId, activeConvId, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setMessages(data.messages);
        setError(null);
        setLoadingMessages(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load conversation history",
        );
        setLoadingMessages(false);
      });

    return () => controller.abort();
  }, [selectedSubjectId, activeConvId]);

  const handleCreateConversation = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedSubjectId || creatingConv) return;

    setCreatingConv(true);
    setError(null);
    try {
      const title = newTitle.trim() || "New Conversation";
      const created = await createConversation(selectedSubjectId, title);
      setConversations((prev) => [created, ...prev]);
      setActiveConvId(created.id);
      setMessages([]);
      setNewTitle("");
      setPreviewDoc(null);
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Failed to create conversation",
      );
    } finally {
      setCreatingConv(false);
    }
  };

  const handleDeleteConversation = async (conv: Conversation) => {
    if (!selectedSubjectId) return;
    if (!window.confirm(`Delete conversation "${conv.title}"?`)) return;

    setError(null);
    try {
      await deleteConversation(selectedSubjectId, conv.id);
      setConversations((prev) => {
        const remaining = prev.filter((c) => c.id !== conv.id);
        if (activeConvId === conv.id) {
          setActiveConvId(remaining.length > 0 ? remaining[0].id : null);
          setMessages([]);
        }
        return remaining;
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Failed to delete conversation",
      );
    }
  };

  const handleSendMessage = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedSubjectId || sending) return;
    const trimmed = question.trim();
    if (!trimmed) {
      setError("Please enter a question.");
      return;
    }

    setSending(true);
    setError(null);
    try {
      let convId = activeConvId;
      if (!convId) {
        const created = await createConversation(
          selectedSubjectId,
          trimmed.slice(0, 60),
        );
        setConversations((prev) => [created, ...prev]);
        setActiveConvId(created.id);
        convId = created.id;
      }

      const res = await sendConversationMessage(
        selectedSubjectId,
        convId,
        trimmed,
      );
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      setQuestion("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="page">
      <section className="panel">
        <div className="status-row">
          <div>
            <h2 className="section-title">Study Assistant</h2>
            <p className="doc-meta">
              Answers are grounded in the selected subject's indexed documents.
            </p>
          </div>
          {providerStatus && (
            <span
              className={`extract-badge ${
                providerStatus.configured
                  ? "extract-badge--completed"
                  : "extract-badge--failed"
              }`}
            >
              {providerStatus.configured
                ? `${providerStatus.provider} · ${providerStatus.model}`
                : `${providerStatus.provider} · Not configured`}
            </span>
          )}
        </div>

        {loadingSubjects && <p className="body-text">Loading subjects...</p>}

        {!loadingSubjects && subjectsError && (
          <div className="notice-box notice-box--error" role="alert">
            {subjectsError}
          </div>
        )}

        {!loadingSubjects && !subjectsError && subjects.length === 0 && (
          <div className="notice-box" role="status">
            Create a subject in <Link to="/subjects">My Subjects</Link> and
            upload study documents before starting a Study Assistant
            conversation.
          </div>
        )}

        {!loadingSubjects && subjects.length > 0 && (
          <div className="assistant-subject-row">
            <label className="form-field">
              <span className="form-label">Active Subject</span>
              <select
                className="form-input"
                aria-label="Active subject"
                value={selectedSubjectId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setSelectedSubjectId(nextId);
                  setSearchParams(nextId ? { subjectId: nextId } : {});
                  setActiveConvId(null);
                  setMessages([]);
                  setPreviewDoc(null);
                }}
              >
                {subjects.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}

        {providerStatus && !providerStatus.configured && (
          <div className="notice-box" role="status">
            <strong>AI provider not configured:</strong> Set{" "}
            <code>GEMINI_API_KEY</code> in the backend environment to generate
            live answers. Conversations and subject retrieval remain ready.
          </div>
        )}
      </section>

      {selectedSubjectId && (
        <div className="assistant-grid">
          <aside className="panel assistant-sidebar">
            <h3 className="module-card-title">Conversations</h3>
            <form
              className="subject-form inline-edit-form assistant-new-conv"
              onSubmit={handleCreateConversation}
            >
              <input
                type="text"
                className="form-input"
                placeholder="Conversation title..."
                aria-label="New conversation title"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                maxLength={200}
              />
              <button
                type="submit"
                className="retry-button"
                disabled={creatingConv}
              >
                {creatingConv ? "Creating..." : "New Conversation"}
              </button>
            </form>

            {conversations.length === 0 ? (
              <p className="doc-meta">No conversations for this subject yet.</p>
            ) : (
              <ul className="conv-list">
                {conversations.map((conv) => (
                  <li
                    key={conv.id}
                    className={`conv-item ${
                      activeConvId === conv.id ? "conv-item--active" : ""
                    }`}
                  >
                    <button
                      type="button"
                      className="conv-select"
                      onClick={() => {
                        setActiveConvId(conv.id);
                        setPreviewDoc(null);
                      }}
                    >
                      {conv.title}
                    </button>
                    <button
                      type="button"
                      className="conv-delete"
                      aria-label={`Delete ${conv.title}`}
                      onClick={() => void handleDeleteConversation(conv)}
                    >
                      ×
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </aside>

          <section className="panel assistant-chat">
            {error && (
              <div className="notice-box notice-box--error" role="alert">
                {error}
              </div>
            )}

            <div className="message-list" aria-live="polite">
              {loadingMessages && (
                <p className="body-text">Loading conversation...</p>
              )}

              {!loadingMessages && messages.length === 0 && (
                <p className="body-text">
                  Ask a question about this subject's uploaded documents to
                  start.
                </p>
              )}

              {!loadingMessages &&
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`msg-bubble msg-bubble--${msg.role}`}
                  >
                    <div className="msg-role">
                      {msg.role === "user" ? "You" : "Study Assistant"}
                    </div>
                    <pre className="segment-text">{msg.content}</pre>

                    {msg.role === "assistant" && msg.citations.length > 0 && (
                      <div className="citation-list">
                        <span className="doc-meta">Sources:</span>
                        {msg.citations.map((cit, i) => (
                          <button
                            key={`${cit.chunk_id}-${i}`}
                            type="button"
                            className="citation-chip"
                            onClick={() =>
                              setPreviewDoc({
                                id: cit.document_id,
                                title: cit.document_title,
                              })
                            }
                          >
                            [{i + 1}] {cit.document_title}
                            {cit.locator_label
                              ? ` (${cit.locator_label})`
                              : ""}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
            </div>

            <form className="assistant-composer" onSubmit={handleSendMessage}>
              <textarea
                className="form-input form-textarea"
                aria-label="Ask a question"
                placeholder="Ask a question grounded in your subject notes..."
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                rows={2}
                maxLength={4000}
                disabled={sending}
              />
              <button
                type="submit"
                className="primary-button"
                disabled={sending}
              >
                {sending ? "Thinking..." : "Send"}
              </button>
            </form>

            {previewDoc && (
              <ExtractedContentPreview
                subjectId={selectedSubjectId}
                documentId={previewDoc.id}
                documentTitle={previewDoc.title}
                refreshKey={0}
                extracting={false}
                onRetry={() => undefined}
                onClose={() => setPreviewDoc(null)}
              />
            )}
          </section>
        </div>
      )}
    </div>
  );
}
