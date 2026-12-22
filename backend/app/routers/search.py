from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import Document
from app.schemas import (
    ChunkGenerateResponse,
    ChunkListResponse,
    ChunkResponse,
    SearchResponse,
    SearchResultItem,
    SearchStatusResponse,
)
from app.services import (
    document_chunking_service,
    document_service,
    search_service,
    subject_service,
)

router = APIRouter(prefix="/api/subjects/{subject_id}", tags=["search"])

DbSession = Annotated[Session, Depends(get_db)]


def _require_subject(db: Session, subject_id: str) -> None:
    if subject_service.get_subject_by_id(db, subject_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )


def _require_document(db: Session, subject_id: str, document_id: str) -> Document:
    _require_subject(db, subject_id)
    document = document_service.get_document_for_subject(db, subject_id, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    return document


@router.post(
    "/documents/{document_id}/chunks/generate",
    response_model=ChunkGenerateResponse,
)
def generate_document_chunks(
    subject_id: str, document_id: str, db: DbSession
) -> ChunkGenerateResponse:
    """Generate or regenerate text chunks and update the search index."""
    document = _require_document(db, subject_id, document_id)
    try:
        stats = document_chunking_service.generate_chunks_for_document(db, document)
    except document_chunking_service.ChunkingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return ChunkGenerateResponse(**stats)


@router.get(
    "/documents/{document_id}/chunks",
    response_model=ChunkListResponse,
)
def get_document_chunks(
    subject_id: str,
    document_id: str,
    db: DbSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ChunkListResponse:
    """List derived text chunks for a document with source locator metadata."""
    document = _require_document(db, subject_id, document_id)
    items, total = document_chunking_service.list_document_chunks(
        db, document.id, offset=offset, limit=limit
    )
    return ChunkListResponse(
        document_id=document.id,
        items=[ChunkResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/search/status", response_model=SearchStatusResponse)
def get_search_status(subject_id: str, db: DbSession) -> SearchStatusResponse:
    """Return indexing readiness and chunk counts for a subject."""
    _require_subject(db, subject_id)
    status_data = search_service.get_subject_search_status(db, subject_id)
    return SearchStatusResponse(**status_data)


@router.get("/search", response_model=SearchResponse)
def search_subject_content(
    subject_id: str,
    db: DbSession,
    q: Annotated[str, Query()],
    category: Annotated[str | None, Query()] = None,
    unit_id: Annotated[str | None, Query()] = None,
    topic_id: Annotated[str | None, Query()] = None,
    document_id: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SearchResponse:
    """Search extracted document chunks scoped strictly to one subject."""
    _require_subject(db, subject_id)

    cleaned_category = (
        document_service.validate_category(category) if category else None
    )
    cleaned_unit_id = (unit_id.strip() or None) if unit_id else None
    cleaned_topic_id = (topic_id.strip() or None) if topic_id else None
    cleaned_doc_id = (document_id.strip() or None) if document_id else None

    if cleaned_unit_id or cleaned_topic_id:
        document_service.validate_associations(
            db, subject_id, cleaned_unit_id, cleaned_topic_id
        )

    if cleaned_doc_id:
        doc = document_service.get_document_for_subject(db, subject_id, cleaned_doc_id)
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document not found for this subject.",
            )

    try:
        items, total, _fts_query = search_service.search_subject_chunks(
            db,
            subject_id=subject_id,
            raw_query=q,
            category=cleaned_category,
            unit_id=cleaned_unit_id,
            topic_id=cleaned_topic_id,
            document_id=cleaned_doc_id,
            offset=offset,
            limit=limit,
        )
    except search_service.SearchQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return SearchResponse(
        subject_id=subject_id,
        query=q.strip(),
        total=total,
        offset=offset,
        limit=limit,
        items=[SearchResultItem(**item) for item in items],
    )
