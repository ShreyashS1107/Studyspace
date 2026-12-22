from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.models.chunk import DocumentChunk
from app.models.document import Document
from app.models.extraction import DocumentExtraction, DocumentTextSegment


class ChunkingError(ValueError):
    """Raised when a document is not eligible for chunk generation."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _find_split_point(segment_text: str, start: int, hard_end: int) -> int:
    """Choose a natural split boundary (paragraph, sentence, or whitespace)."""
    window = segment_text[start:hard_end]
    min_cut = len(window) // 2

    # 1. Paragraph break
    idx = window.rfind("\n\n")
    if idx >= min_cut:
        return start + idx + 2

    # 2. Single newline
    idx = window.rfind("\n")
    if idx >= min_cut:
        return start + idx + 1

    # 3. Sentence boundary
    for sep in (". ", "? ", "! "):
        idx = window.rfind(sep)
        if idx >= min_cut:
            return start + idx + len(sep)

    # 4. Whitespace boundary
    idx = window.rfind(" ")
    if idx >= min_cut:
        return start + idx + 1

    return hard_end


def split_text_into_chunks(
    content: str,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[str]:
    """Split a single segment's text into overlapping character-based chunks."""
    cleaned = content.strip()
    if not cleaned:
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    overlap = max(0, min(chunk_overlap, chunk_size // 2))

    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)

    while start < total_len:
        hard_end = min(start + chunk_size, total_len)
        if hard_end == total_len:
            piece = cleaned[start:hard_end].strip()
            if piece:
                chunks.append(piece)
            break

        end = _find_split_point(cleaned, start, hard_end)
        if end <= start:
            end = hard_end

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        next_start = max(start + 1, end - overlap)
        # Avoid starting mid-word when stepping back for overlap.
        if next_start > start and next_start < end and not cleaned[next_start - 1].isspace():
            ws = cleaned.find(" ", next_start, end)
            if ws != -1 and ws + 1 < end:
                next_start = ws + 1
        start = next_start

    return chunks


def delete_fts_for_document(db: Session, document_id: str) -> None:
    """Remove all FTS5 entries belonging to a document."""
    db.execute(
        text("DELETE FROM document_chunks_fts WHERE document_id = :doc_id"),
        {"doc_id": document_id},
    )


def delete_fts_for_subject(db: Session, subject_id: str) -> None:
    """Remove all FTS5 entries belonging to a subject."""
    db.execute(
        text("DELETE FROM document_chunks_fts WHERE subject_id = :subject_id"),
        {"subject_id": subject_id},
    )


def generate_chunks_for_document(
    db: Session,
    document: Document,
    *,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> dict[str, object]:
    """Generate and index chunks for a document's completed/partial extraction."""
    extraction = db.scalar(
        select(DocumentExtraction).where(
            DocumentExtraction.document_id == document.id
        )
    )
    if extraction is None or extraction.status not in {"completed", "partial"}:
        raise ChunkingError(
            "Document must have a completed or partial text extraction before generating chunks."
        )

    segments = list(
        db.scalars(
            select(DocumentTextSegment)
            .where(DocumentTextSegment.extraction_id == extraction.id)
            .order_by(DocumentTextSegment.sequence_number.asc())
        ).all()
    )

    size = chunk_size if chunk_size is not None else settings.chunk_size_chars
    overlap = (
        chunk_overlap if chunk_overlap is not None else settings.chunk_overlap_chars
    )

    new_chunks: list[DocumentChunk] = []
    characters_processed = 0
    now = _utc_now()

    for segment in segments:
        pieces = split_text_into_chunks(
            segment.text, chunk_size=size, chunk_overlap=overlap
        )
        characters_processed += len(segment.text.strip())
        for piece in pieces:
            new_chunks.append(
                DocumentChunk(
                    id=str(uuid4()),
                    subject_id=document.subject_id,
                    document_id=document.id,
                    extraction_id=extraction.id,
                    segment_id=segment.id,
                    sequence_number=len(new_chunks),
                    locator_type=segment.locator_type,
                    locator_index=segment.locator_index,
                    locator_label=segment.locator_label,
                    text=piece,
                    character_count=len(piece),
                    created_at=now,
                    updated_at=now,
                )
            )

    try:
        # Replace previous chunks and FTS5 entries atomically.
        delete_fts_for_document(db, document.id)
        db.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
        )

        if new_chunks:
            db.add_all(new_chunks)
            db.flush()
            for chunk in new_chunks:
                db.execute(
                    text(
                        """
                        INSERT INTO document_chunks_fts (chunk_id, subject_id, document_id, text)
                        VALUES (:chunk_id, :subject_id, :document_id, :text)
                        """
                    ),
                    {
                        "chunk_id": chunk.id,
                        "subject_id": chunk.subject_id,
                        "document_id": chunk.document_id,
                        "text": chunk.text,
                    },
                )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "status": "completed" if new_chunks else "empty",
        "document_id": document.id,
        "total_segments": len(segments),
        "chunks_generated": len(new_chunks),
        "characters_processed": characters_processed,
    }


def list_document_chunks(
    db: Session,
    document_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[DocumentChunk], int]:
    total = (
        db.scalar(
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
        )
        or 0
    )
    stmt = (
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.sequence_number.asc())
        .offset(offset)
        .limit(limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total
