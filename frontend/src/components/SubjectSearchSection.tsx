import { type FormEvent, useEffect, useState } from "react";
import { DOCUMENT_CATEGORIES } from "../api/documents";
import {
  getSearchStatus,
  type SearchResultItem,
  type SearchStatusResponse,
  searchSubject,
} from "../api/search";
import {
  listTopics,
  listUnits,
  type Topic,
  type Unit,
} from "../api/syllabus";
import { ExtractedContentPreview } from "./ExtractedContentPreview";

interface SubjectSearchSectionProps {
  subjectId: string;
}

export function SubjectSearchSection({ subjectId }: SubjectSearchSectionProps) {
  const [status, setStatus] = useState<SearchStatusResponse | null>(null);
  const [units, setUnits] = useState<Unit[]>([]);
  const [topicsByUnit, setTopicsByUnit] = useState<Record<string, Topic[]>>({});

  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [unitId, setUnitId] = useState("");
  const [topicId, setTopicId] = useState("");

  const [hasSearched, setHasSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [total, setTotal] = useState(0);
  const [previewDoc, setPreviewDoc] = useState<{
    id: string;
    title: string;
  } | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    getSearchStatus(subjectId, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setStatus(data);
      })
      .catch(() => {
        // Non-blocking status display.
      });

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
        // Filter lists remain optional.
      });

    return () => controller.abort();
  }, [subjectId]);

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setError("Please enter a keyword or phrase to search.");
      return;
    }

    setLoading(true);
    setError(null);
    setHasSearched(true);
    setPreviewDoc(null);
    try {
      const data = await searchSubject(subjectId, trimmed, {
        category: category || undefined,
        unit_id: unitId || undefined,
        topic_id: topicId || undefined,
        limit: 20,
      });
      setResults(data.items);
      setTotal(data.total);
      const latestStatus = await getSearchStatus(subjectId);
      setStatus(latestStatus);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Search failed");
      setResults([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  };

  const availableTopics = unitId ? (topicsByUnit[unitId] ?? []) : [];

  return (
    <section className="panel" aria-label="Search Subject Documents">
      <div className="status-row">
        <h2 className="section-title">Search Subject Content</h2>
        {status && (
          <span className="doc-meta">
            {status.indexed_documents}/{status.total_eligible_documents} docs
            indexed · {status.total_chunks_indexed} chunk(s)
          </span>
        )}
      </div>

      <form className="subject-form doc-upload-form" onSubmit={handleSearch}>
        <div className="add-topic-form">
          <input
            type="search"
            className="form-input"
            aria-label="Search keywords or phrase"
            placeholder='Search keywords or "exact phrase"...'
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button type="submit" className="primary-button" disabled={loading}>
            {loading ? "Searching..." : "Search"}
          </button>
        </div>

        <div className="doc-filters search-filters">
          <select
            className="form-input"
            aria-label="Search filter category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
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
            aria-label="Search filter unit"
            value={unitId}
            onChange={(e) => {
              setUnitId(e.target.value);
              setTopicId("");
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
            aria-label="Search filter topic"
            value={topicId}
            onChange={(e) => setTopicId(e.target.value)}
            disabled={!unitId}
          >
            <option value="">All Topics</option>
            {availableTopics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </select>
        </div>
      </form>

      {error && (
        <div className="notice-box notice-box--error" role="alert">
          {error}
        </div>
      )}

      {!loading && !error && hasSearched && results.length === 0 && (
        <p className="body-text">No matching content found in this subject.</p>
      )}

      {!loading && !error && results.length > 0 && (
        <div className="search-results">
          <p className="doc-meta">
            {total} matching chunk(s) found
          </p>
          <ul className="doc-list">
            {results.map((item) => (
              <li key={item.chunk_id} className="doc-item">
                <div className="status-row">
                  <div>
                    <div className="doc-title-row">
                      <strong className="doc-title">{item.document_title}</strong>
                      <span className="placeholder-tag">{item.category}</span>
                      <span className="extract-badge extract-badge--completed">
                        {item.locator_label ||
                          `${item.locator_type} ${item.locator_index}`}
                      </span>
                    </div>
                    <p className="topic-description">{item.snippet}</p>
                    <p className="doc-meta">
                      {item.original_filename} · Relevance score:{" "}
                      {item.score.toFixed(4)}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="retry-button"
                    onClick={() =>
                      setPreviewDoc({
                        id: item.document_id,
                        title: item.document_title,
                      })
                    }
                  >
                    Open Preview
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {previewDoc && (
        <ExtractedContentPreview
          subjectId={subjectId}
          documentId={previewDoc.id}
          documentTitle={previewDoc.title}
          refreshKey={0}
          extracting={false}
          onRetry={() => undefined}
          onClose={() => setPreviewDoc(null)}
        />
      )}
    </section>
  );
}
