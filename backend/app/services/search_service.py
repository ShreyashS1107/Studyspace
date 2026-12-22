import re
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.extraction import DocumentExtraction

_PHRASE_OR_TERM_RE = re.compile(r'"([^"]+)"|(\S+)')
_TOKEN_CLEAN_RE = re.compile(r"[^\w]+", re.UNICODE)


class SearchQueryError(ValueError):
    """Raised when a search query is empty or cannot be parsed safely."""


def build_fts_query(raw_query: str) -> str:
    """Convert user search text into a safe parameterized FTS5 MATCH query.

    Supports quoted phrases ("CPU scheduling") and multi-word keyword queries.
    All individual tokens are quoted so FTS5 operators/punctuation cannot crash
    or inject syntax errors.
    """
    cleaned = raw_query.strip()
    if not cleaned:
        raise SearchQueryError("Search query must not be empty.")

    parts: list[str] = []
    for phrase, token in _PHRASE_OR_TERM_RE.findall(cleaned):
        if phrase:
            words = [w for w in _TOKEN_CLEAN_RE.split(phrase) if w]
            if words:
                escaped = " ".join(words).replace('"', '""')
                parts.append(f'"{escaped}"')
        elif token:
            words = [w for w in _TOKEN_CLEAN_RE.split(token) if w]
            for word in words:
                escaped = word.replace('"', '""')
                parts.append(f'"{escaped}"')

    if not parts:
        raise SearchQueryError("Search query must contain at least one word.")

    return " AND ".join(parts)


def is_fts5_available(db: Session) -> bool:
    try:
        row = db.execute(
            text(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_chunks_fts'"
            )
        ).first()
        return row is not None
    except Exception:
        return False


def get_subject_search_status(db: Session, subject_id: str) -> dict[str, Any]:
    eligible_doc_ids = set(
        db.scalars(
            select(Document.id)
            .join(DocumentExtraction, DocumentExtraction.document_id == Document.id)
            .where(
                Document.subject_id == subject_id,
                DocumentExtraction.status.in_(["completed", "partial"]),
            )
        ).all()
    )

    indexed_doc_ids = set(
        db.scalars(
            select(DocumentChunk.document_id)
            .where(DocumentChunk.subject_id == subject_id)
            .distinct()
        ).all()
    )

    total_chunks = (
        db.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.subject_id == subject_id)
        )
        or 0
    )

    needing_indexing = len(eligible_doc_ids - indexed_doc_ids)

    return {
        "subject_id": subject_id,
        "fts5_available": is_fts5_available(db),
        "total_eligible_documents": len(eligible_doc_ids),
        "indexed_documents": len(indexed_doc_ids & eligible_doc_ids),
        "documents_needing_indexing": needing_indexing,
        "total_chunks_indexed": total_chunks,
    }


def search_subject_chunks(
    db: Session,
    *,
    subject_id: str,
    raw_query: str,
    category: str | None = None,
    unit_id: str | None = None,
    topic_id: str | None = None,
    document_id: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[dict[str, Any]], int, str]:
    """Run a relevance-ranked subject-scoped FTS5 keyword search."""
    fts_query = build_fts_query(raw_query)

    filters = [
        "f.subject_id = :subject_id",
        "c.subject_id = :subject_id",
        "d.subject_id = :subject_id",
        "document_chunks_fts MATCH :fts_query",
    ]
    params: dict[str, Any] = {
        "subject_id": subject_id,
        "fts_query": fts_query,
        "limit": limit,
        "offset": offset,
    }

    if category:
        filters.append("d.category = :category")
        params["category"] = category
    if unit_id:
        filters.append("d.unit_id = :unit_id")
        params["unit_id"] = unit_id
    if topic_id:
        filters.append("d.topic_id = :topic_id")
        params["topic_id"] = topic_id
    if document_id:
        filters.append("d.id = :document_id")
        params["document_id"] = document_id

    where_sql = " AND ".join(filters)

    count_sql = f"""
        SELECT COUNT(*)
        FROM document_chunks_fts AS f
        JOIN document_chunks AS c ON c.id = f.chunk_id
        JOIN documents AS d ON d.id = c.document_id
        WHERE {where_sql}
    """

    rows_sql = f"""
        SELECT
            c.id AS chunk_id,
            c.document_id AS document_id,
            d.title AS document_title,
            d.original_filename AS original_filename,
            d.category AS category,
            c.segment_id AS segment_id,
            c.locator_type AS locator_type,
            c.locator_index AS locator_index,
            c.locator_label AS locator_label,
            snippet(document_chunks_fts, 3, '', '', '...', 24) AS snippet,
            bm25(document_chunks_fts) AS bm25_rank
        FROM document_chunks_fts AS f
        JOIN document_chunks AS c ON c.id = f.chunk_id
        JOIN documents AS d ON d.id = c.document_id
        WHERE {where_sql}
        ORDER BY bm25(document_chunks_fts) ASC, c.sequence_number ASC
        LIMIT :limit OFFSET :offset
    """

    try:
        total = db.execute(text(count_sql), params).scalar() or 0
        rows = db.execute(text(rows_sql), params).mappings().all()
    except OperationalError as exc:
        raise SearchQueryError("Search query could not be executed.") from exc

    results: list[dict[str, Any]] = []
    for row in rows:
        bm25_val = float(row["bm25_rank"])
        results.append(
            {
                "chunk_id": row["chunk_id"],
                "document_id": row["document_id"],
                "document_title": row["document_title"],
                "original_filename": row["original_filename"],
                "category": row["category"],
                "segment_id": row["segment_id"],
                "locator_type": row["locator_type"],
                "locator_index": row["locator_index"],
                "locator_label": row["locator_label"],
                "snippet": row["snippet"],
                "rank": bm25_val,
                "score": round(abs(bm25_val), 6),
            }
        )

    return results, int(total), fts_query
