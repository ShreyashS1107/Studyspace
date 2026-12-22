import { useEffect, useState } from "react";
import {
  type ExtractionStatusResponse,
  getExtractionSegments,
  getExtractionStatus,
  type TextSegment,
} from "../api/extraction";

interface ExtractedContentPreviewProps {
  subjectId: string;
  documentId: string;
  documentTitle: string;
  refreshKey: number;
  onClose: () => void;
  onRetry: () => void;
  extracting: boolean;
}

const PAGE_SIZE = 20;

export function ExtractedContentPreview({
  subjectId,
  documentId,
  documentTitle,
  refreshKey,
  onClose,
  onRetry,
  extracting,
}: ExtractedContentPreviewProps) {
  const [status, setStatus] = useState<ExtractionStatusResponse | null>(null);
  const [segments, setSegments] = useState<TextSegment[]>([]);
  const [totalSegments, setTotalSegments] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    Promise.all([
      getExtractionStatus(subjectId, documentId, controller.signal),
      getExtractionSegments(subjectId, documentId, offset, PAGE_SIZE, controller.signal),
    ])
      .then(([statusData, segData]) => {
        if (controller.signal.aborted) return;
        setStatus(statusData);
        setSegments(segData.items);
        setTotalSegments(segData.total);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load extracted content",
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, [subjectId, documentId, offset, refreshKey]);

  const hasPrev = offset > 0;
  const hasNext = offset + PAGE_SIZE < totalSegments;

  return (
    <div className="extract-preview" role="region" aria-label={`Extracted text for ${documentTitle}`}>
      <div className="status-row">
        <div>
          <h3 className="module-card-title">Extracted Text: {documentTitle}</h3>
          {status && (
            <p className="doc-meta">
              Status: <strong>{status.status}</strong>
              {status.character_count > 0 && ` · ${status.character_count.toLocaleString()} chars`}
              {status.segment_count > 0 && ` · ${status.segment_count} segment(s)`}
              {status.page_count !== null && ` · ${status.page_count} page(s)`}
              {status.slide_count !== null && ` · ${status.slide_count} slide(s)`}
              {status.extractor_name && ` · ${status.extractor_name}`}
            </p>
          )}
        </div>
        <div className="status-actions">
          <button
            type="button"
            className="retry-button"
            onClick={onRetry}
            disabled={extracting}
          >
            {extracting ? "Extracting..." : "Re-extract"}
          </button>
          <button type="button" className="retry-button" onClick={onClose}>
            Close
          </button>
        </div>
      </div>

      {loading && <p className="body-text">Loading extracted content...</p>}

      {!loading && error && (
        <div className="notice-box notice-box--error" role="alert">
          {error}
        </div>
      )}

      {!loading && !error && status?.status === "partial" && status.error_message && (
        <div className="notice-box" role="status">
          <strong>Partial extraction:</strong> {status.error_message}
        </div>
      )}

      {!loading && !error && status?.status === "failed" && (
        <div className="notice-box notice-box--error" role="alert">
          <strong>Extraction failed</strong>
          {status.error_code ? ` (${status.error_code})` : ""}:{" "}
          {status.error_message || "No usable text could be extracted."}
        </div>
      )}

      {!loading && !error && status?.status === "pending" && (
        <p className="body-text">
          Text has not been extracted for this document yet. Click{" "}
          <strong>Re-extract</strong> to run extraction now.
        </p>
      )}

      {!loading && !error && segments.length > 0 && (
        <>
          <div className="segment-list">
            {segments.map((seg) => (
              <div key={seg.id} className="segment-card">
                <div className="segment-label">
                  {seg.locator_label || `${seg.locator_type} ${seg.locator_index}`}
                </div>
                <pre className="segment-text">{seg.text}</pre>
              </div>
            ))}
          </div>

          {totalSegments > PAGE_SIZE && (
            <div className="status-row segment-pagination">
              <span className="doc-meta">
                Showing {offset + 1}–{Math.min(offset + PAGE_SIZE, totalSegments)} of{" "}
                {totalSegments} segments
              </span>
              <div className="status-actions">
                <button
                  type="button"
                  className="retry-button"
                  disabled={!hasPrev}
                  onClick={() => {
                    setLoading(true);
                    setOffset(Math.max(0, offset - PAGE_SIZE));
                  }}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="retry-button"
                  disabled={!hasNext}
                  onClick={() => {
                    setLoading(true);
                    setOffset(offset + PAGE_SIZE);
                  }}
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
