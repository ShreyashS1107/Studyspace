import { useMemo, useState } from "react";
import type { ExamSourceRef } from "../api/exams";
import type {
  FlashcardProgressItem,
  FlashcardReviewStatus,
} from "../api/visualLearning";

interface Flashcard {
  id: string;
  front: string;
  back: string;
  topic?: string;
  source_references?: ExamSourceRef[];
}

interface FlashcardViewerProps {
  content: Record<string, unknown>;
  progress: Record<string, FlashcardProgressItem>;
  onUpdateProgress: (cardId: string, status: FlashcardReviewStatus) => Promise<void>;
}

export function FlashcardViewer({
  content,
  progress,
  onUpdateProgress,
}: FlashcardViewerProps) {
  const baseCards = useMemo(
    () => (Array.isArray(content.cards) ? (content.cards as Flashcard[]) : []),
    [content.cards],
  );
  const [order, setOrder] = useState<string[]>(() => baseCards.map((c) => c.id));
  const [idx, setIdx] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [saving, setSaving] = useState(false);

  const orderedCards = useMemo(() => {
    const map = new Map(baseCards.map((c) => [c.id, c]));
    return order.map((id) => map.get(id)).filter((c): c is Flashcard => Boolean(c));
  }, [baseCards, order]);

  if (orderedCards.length === 0) {
    return <p className="status-detail">No flashcards in this set.</p>;
  }

  const card = orderedCards[Math.min(idx, orderedCards.length - 1)];
  const cardProg = progress[card.id];
  const understoodCount = baseCards.filter(
    (c) => progress[c.id]?.review_status === "understood",
  ).length;
  const revisionCount = baseCards.filter(
    (c) => progress[c.id]?.review_status === "needs_revision",
  ).length;

  const handleShuffle = () => {
    const copy = [...order];
    for (let i = copy.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    setOrder(copy);
    setIdx(0);
    setFlipped(false);
  };

  const handleMark = async (status: FlashcardReviewStatus) => {
    setSaving(true);
    try {
      await onUpdateProgress(card.id, status);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="vl-flashcard-wrap">
      <div className="planner-overview-grid">
        <div className="planner-stat-card">
          <span className="planner-stat-label">Card Progress</span>
          <strong className="planner-stat-value">
            {idx + 1} / {orderedCards.length}
          </strong>
        </div>
        <div className="planner-stat-card">
          <span className="planner-stat-label">Understood</span>
          <strong className="planner-stat-value">{understoodCount}</strong>
        </div>
        <div className="planner-stat-card">
          <span className="planner-stat-label">Needs Revision</span>
          <strong className="planner-stat-value">{revisionCount}</strong>
        </div>
      </div>

      <button
        type="button"
        className={`vl-flashcard ${flipped ? "vl-flashcard--flipped" : ""}`}
        onClick={() => setFlipped((f) => !f)}
        aria-label={flipped ? "Show front of flashcard" : "Flip flashcard to see answer"}
      >
        <span className="vl-flashcard-side">
          {flipped ? "Back (Answer)" : "Front (Question)"}
          {card.topic ? ` · ${card.topic}` : ""}
        </span>
        <span className="vl-flashcard-text">
          {flipped ? card.back : card.front}
        </span>
        <span className="planner-task-meta">
          {flipped ? "Click to show question" : "Click to flip and reveal answer"}
        </span>
      </button>

      {flipped && card.source_references && card.source_references.length > 0 && (
        <p className="planner-task-meta">
          Sources:{" "}
          {card.source_references
            .map((r) =>
              r.locator_label
                ? `${r.document_title} (${r.locator_label})`
                : r.document_title,
            )
            .join(", ")}
        </p>
      )}

      <div className="vl-toolbar">
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={idx === 0}
            onClick={() => {
              setIdx((i) => Math.max(0, i - 1));
              setFlipped(false);
            }}
          >
            ← Previous
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setFlipped((f) => !f)}
          >
            Flip Card
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={idx >= orderedCards.length - 1}
            onClick={() => {
              setIdx((i) => Math.min(orderedCards.length - 1, i + 1));
              setFlipped(false);
            }}
          >
            Next →
          </button>
          <button type="button" className="btn-secondary" onClick={handleShuffle}>
            Shuffle
          </button>
        </div>

        <div className="form-actions">
          <button
            type="button"
            className="btn-primary"
            disabled={saving}
            onClick={() => handleMark("understood")}
          >
            Mark Understood
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={saving}
            onClick={() => handleMark("needs_revision")}
          >
            Needs Revision
          </button>
        </div>
      </div>

      {cardProg && (
        <p className="planner-task-meta">
          Current status: <strong>{cardProg.review_status}</strong> · Reviewed{" "}
          {cardProg.review_count} time(s)
        </p>
      )}
    </div>
  );
}
