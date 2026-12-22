from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.document import Document
from app.models.extraction import DocumentExtraction, DocumentTextSegment
from app.services.extractors import (
    ExtractionError,
    ExtractionResult,
    extract_docx,
    extract_pdf,
    extract_pptx,
    extract_txt,
)
from app.services.storage_service import StorageBackend, StorageError

_EXTRACTORS = {
    ".pdf": extract_pdf,
    ".docx": extract_docx,
    ".pptx": extract_pptx,
    ".txt": extract_txt,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_extraction_for_document(
    db: Session, document_id: str
) -> DocumentExtraction | None:
    stmt = select(DocumentExtraction).where(
        DocumentExtraction.document_id == document_id
    )
    return db.scalar(stmt)


def list_segments(
    db: Session,
    extraction_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[DocumentTextSegment], int]:
    total = (
        db.scalar(
            select(func.count())
            .select_from(DocumentTextSegment)
            .where(DocumentTextSegment.extraction_id == extraction_id)
        )
        or 0
    )
    stmt = (
        select(DocumentTextSegment)
        .where(DocumentTextSegment.extraction_id == extraction_id)
        .order_by(DocumentTextSegment.sequence_number.asc())
        .offset(offset)
        .limit(limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total


def _run_extractor(extension: str, content: bytes) -> ExtractionResult:
    extractor = _EXTRACTORS.get(extension.lower())
    if extractor is None:
        raise ExtractionError(
            "UNSUPPORTED_FORMAT",
            f"No text extractor is available for '{extension}'.",
        )
    return extractor(content)


def _persist_success(
    db: Session,
    document: Document,
    existing: DocumentExtraction | None,
    result: ExtractionResult,
) -> DocumentExtraction:
    combined = result.combined_text
    now = _utc_now()

    if existing is None:
        extraction = DocumentExtraction(document_id=document.id)
        db.add(extraction)
        db.flush()
    else:
        extraction = existing
        # Clear FTS5 entries before removing segments (chunks cascade via FK).
        from app.services.document_chunking_service import delete_fts_for_document

        delete_fts_for_document(db, document.id)
        db.execute(
            delete(DocumentTextSegment).where(
                DocumentTextSegment.extraction_id == extraction.id
            )
        )

    extraction.status = result.status
    extraction.extracted_text = combined
    extraction.character_count = len(combined)
    extraction.segment_count = len(result.segments)
    extraction.page_count = result.page_count
    extraction.slide_count = result.slide_count
    extraction.extractor_name = result.extractor_name
    extraction.extractor_version = result.extractor_version
    extraction.extracted_at = now
    extraction.error_code = result.warning_code
    extraction.error_message = result.warning_message
    extraction.updated_at = now

    for seg in result.segments:
        db.add(
            DocumentTextSegment(
                extraction_id=extraction.id,
                sequence_number=seg.sequence_number,
                locator_type=seg.locator_type,
                locator_index=seg.locator_index,
                locator_label=seg.locator_label,
                text=seg.text,
            )
        )

    db.commit()
    db.refresh(extraction)
    return extraction


def _persist_failure(
    db: Session,
    document: Document,
    existing: DocumentExtraction | None,
    error_code: str,
    error_message: str,
) -> DocumentExtraction:
    now = _utc_now()
    # Preserve any prior successful/partial extraction rather than overwriting valid text.
    if existing is not None and existing.status in {"completed", "partial"}:
        return existing

    if existing is None:
        extraction = DocumentExtraction(document_id=document.id)
        db.add(extraction)
    else:
        extraction = existing

    extraction.status = "failed"
    extraction.extracted_text = ""
    extraction.character_count = 0
    extraction.segment_count = 0
    extraction.extracted_at = now
    extraction.error_code = error_code
    extraction.error_message = error_message
    extraction.updated_at = now

    db.commit()
    db.refresh(extraction)
    return extraction


def extract_document(
    db: Session,
    storage: StorageBackend,
    document: Document,
) -> tuple[DocumentExtraction, bool]:
    """Run (or retry) extraction for a document.

    Returns `(extraction, succeeded)` where `succeeded` is True when this run
    produced `completed` or `partial` output. On a failed retry of an already
    extracted document, the previous valid extraction is preserved intact and
    `succeeded` is False.
    """
    existing = get_extraction_for_document(db, document.id)

    try:
        content = storage.read_bytes(document.storage_key)
    except StorageError:
        extraction = _persist_failure(
            db,
            document,
            existing,
            "FILE_NOT_FOUND",
            "Original stored file could not be read from storage.",
        )
        return extraction, False

    try:
        result = _run_extractor(document.file_extension, content)
        combined_len = len(result.combined_text)
        if combined_len > settings.max_extracted_chars:
            raise ExtractionError(
                "EXTRACTION_LIMIT_EXCEEDED",
                f"Extracted text ({combined_len:,} chars) exceeds the limit of {settings.max_extracted_chars:,} chars.",
            )
    except ExtractionError as exc:
        extraction = _persist_failure(db, document, existing, exc.code, exc.message)
        return extraction, False
    except Exception:
        extraction = _persist_failure(
            db,
            document,
            existing,
            "UNEXPECTED_EXTRACTION_ERROR",
            "An unexpected error occurred while extracting text from this document.",
        )
        return extraction, False

    extraction = _persist_success(db, document, existing, result)

    # Automatically rebuild derived chunks & search index; never invalidate extraction on failure.
    try:
        from app.services.document_chunking_service import (
            generate_chunks_for_document,
        )

        generate_chunks_for_document(db, document)
    except Exception:
        db.rollback()

    return extraction, True
