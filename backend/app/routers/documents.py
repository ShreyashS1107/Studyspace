from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.document import Document
from app.models.extraction import DocumentExtraction
from app.schemas import (
    DocumentListResponse,
    DocumentResponse,
    DocumentUpdate,
    ExtractionContentResponse,
    ExtractionSegmentsResponse,
    ExtractionStatusResponse,
    TextSegmentResponse,
)
from app.services import (
    document_extraction_service,
    document_service,
    subject_service,
)
from app.services.file_validation import (
    FileValidationError,
    sanitize_filename,
    validate_uploaded_file,
)
from app.services.storage_service import StorageBackend, StorageError, get_storage

router = APIRouter(
    prefix="/api/subjects/{subject_id}/documents",
    tags=["documents"],
)

DbSession = Annotated[Session, Depends(get_db)]
Storage = Annotated[StorageBackend, Depends(get_storage)]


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


def _to_document_response(document: Document) -> DocumentResponse:
    extraction_status = document.extraction.status if document.extraction else "pending"
    return DocumentResponse(
        id=document.id,
        subject_id=document.subject_id,
        unit_id=document.unit_id,
        topic_id=document.topic_id,
        title=document.title,
        original_filename=document.original_filename,
        file_extension=document.file_extension,
        mime_type=document.mime_type,
        file_size=document.file_size,
        category=document.category,
        description=document.description,
        extraction_status=extraction_status,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def _to_extraction_status(
    document_id: str, extraction: DocumentExtraction | None
) -> ExtractionStatusResponse:
    if extraction is None:
        return ExtractionStatusResponse(
            document_id=document_id,
            status="pending",
            character_count=0,
            segment_count=0,
            page_count=None,
            slide_count=None,
            extractor_name=None,
            extractor_version=None,
            extracted_at=None,
            error_code=None,
            error_message=None,
            updated_at=None,
        )
    return ExtractionStatusResponse(
        document_id=document_id,
        status=extraction.status,
        character_count=extraction.character_count,
        segment_count=extraction.segment_count,
        page_count=extraction.page_count,
        slide_count=extraction.slide_count,
        extractor_name=extraction.extractor_name,
        extractor_version=extraction.extractor_version,
        extracted_at=extraction.extracted_at,
        error_code=extraction.error_code,
        error_message=extraction.error_message,
        updated_at=extraction.updated_at,
    )


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    subject_id: str,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()],
    category: Annotated[str, Form()],
    db: DbSession,
    storage: Storage,
    description: Annotated[str | None, Form()] = None,
    unit_id: Annotated[str | None, Form()] = None,
    topic_id: Annotated[str | None, Form()] = None,
) -> DocumentResponse:
    """Upload a supported document and trigger initial text extraction."""
    _require_subject(db, subject_id)

    cleaned_title = title.strip()
    if not cleaned_title or len(cleaned_title) > 200:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Document title must be between 1 and 200 characters.",
        )

    cleaned_category = document_service.validate_category(category)
    cleaned_description = (description.strip() or None) if description else None
    cleaned_unit_id = (unit_id.strip() or None) if unit_id else None
    cleaned_topic_id = (topic_id.strip() or None) if topic_id else None

    document_service.validate_associations(
        db, subject_id, cleaned_unit_id, cleaned_topic_id
    )

    content = await file.read(settings.max_upload_size_bytes + 1)
    try:
        validated = validate_uploaded_file(
            raw_filename=file.filename,
            client_content_type=file.content_type,
            content=content,
            max_size_bytes=settings.max_upload_size_bytes,
        )
    except FileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    try:
        document = document_service.create_document(
            db,
            storage,
            subject_id=subject_id,
            title=cleaned_title,
            category=cleaned_category,
            description=cleaned_description,
            unit_id=cleaned_unit_id,
            topic_id=cleaned_topic_id,
            validated_file=validated,
            content=content,
        )
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded file.",
        ) from exc

    # Trigger synchronous text extraction; failures do NOT invalidate the upload.
    document_extraction_service.extract_document(db, storage, document)
    db.refresh(document)

    return _to_document_response(document)


@router.get("", response_model=DocumentListResponse)
def list_documents(
    subject_id: str,
    db: DbSession,
    category: Annotated[str | None, Query()] = None,
    unit_id: Annotated[str | None, Query()] = None,
    topic_id: Annotated[str | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> DocumentListResponse:
    """List documents for a subject with optional filtering and pagination."""
    _require_subject(db, subject_id)
    cleaned_category = (
        document_service.validate_category(category) if category else None
    )
    items, total = document_service.list_documents(
        db,
        subject_id=subject_id,
        category=cleaned_category,
        unit_id=unit_id or None,
        topic_id=topic_id or None,
        offset=offset,
        limit=limit,
    )
    return DocumentListResponse(
        items=[_to_document_response(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    subject_id: str, document_id: str, db: DbSession
) -> DocumentResponse:
    """Retrieve metadata for a single document scoped to its subject."""
    document = _require_document(db, subject_id, document_id)
    return _to_document_response(document)


@router.patch("/{document_id}", response_model=DocumentResponse)
def update_document(
    subject_id: str,
    document_id: str,
    payload: DocumentUpdate,
    db: DbSession,
) -> DocumentResponse:
    """Update document metadata and unit/topic associations."""
    document = _require_document(db, subject_id, document_id)
    updated = document_service.update_document(db, document, payload)
    return _to_document_response(updated)


@router.get("/{document_id}/download")
def download_document(
    subject_id: str,
    document_id: str,
    db: DbSession,
    storage: Storage,
    inline: Annotated[bool, Query()] = False,
) -> FileResponse:
    """Download (or inline-preview PDF) the original stored file safely."""
    document = _require_document(db, subject_id, document_id)
    try:
        path = storage.resolve_path(document.storage_key)
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored file reference is invalid.",
        ) from exc

    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored file could not be found on disk.",
        )

    safe_download_name = sanitize_filename(
        document.original_filename, fallback_ext=document.file_extension
    )
    disposition = (
        "inline" if (inline and document.file_extension == ".pdf") else "attachment"
    )
    return FileResponse(
        path=path,
        media_type=document.mime_type,
        filename=safe_download_name,
        content_disposition_type=disposition,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    subject_id: str,
    document_id: str,
    db: DbSession,
    storage: Storage,
) -> Response:
    """Delete both document metadata (plus extraction) and the stored file."""
    document = _require_document(db, subject_id, document_id)
    document_service.delete_document(db, storage, document)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Text Extraction Endpoints ---


@router.get(
    "/{document_id}/extraction",
    response_model=ExtractionStatusResponse,
)
def get_extraction_status(
    subject_id: str, document_id: str, db: DbSession
) -> ExtractionStatusResponse:
    """Return extraction status and metadata for a document."""
    document = _require_document(db, subject_id, document_id)
    extraction = document_extraction_service.get_extraction_for_document(
        db, document.id
    )
    return _to_extraction_status(document.id, extraction)


@router.post(
    "/{document_id}/extract",
    response_model=ExtractionStatusResponse,
)
def trigger_extraction(
    subject_id: str,
    document_id: str,
    db: DbSession,
    storage: Storage,
) -> ExtractionStatusResponse:
    """Trigger or retry text extraction for an existing document."""
    document = _require_document(db, subject_id, document_id)
    if not storage.exists(document.storage_key):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored file could not be found on disk.",
        )
    extraction, _succeeded = document_extraction_service.extract_document(
        db, storage, document
    )
    return _to_extraction_status(document.id, extraction)


@router.get(
    "/{document_id}/extraction/content",
    response_model=ExtractionContentResponse,
)
def get_extraction_content(
    subject_id: str, document_id: str, db: DbSession
) -> ExtractionContentResponse:
    """Return combined extracted text for a document."""
    document = _require_document(db, subject_id, document_id)
    extraction = document_extraction_service.get_extraction_for_document(
        db, document.id
    )
    if extraction is None:
        return ExtractionContentResponse(
            document_id=document.id,
            status="pending",
            character_count=0,
            extracted_text="",
        )
    return ExtractionContentResponse(
        document_id=document.id,
        status=extraction.status,
        character_count=extraction.character_count,
        extracted_text=extraction.extracted_text,
    )


@router.get(
    "/{document_id}/extraction/segments",
    response_model=ExtractionSegmentsResponse,
)
def get_extraction_segments(
    subject_id: str,
    document_id: str,
    db: DbSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ExtractionSegmentsResponse:
    """Return ordered, paginated structured text segments for a document."""
    document = _require_document(db, subject_id, document_id)
    extraction = document_extraction_service.get_extraction_for_document(
        db, document.id
    )
    if extraction is None:
        return ExtractionSegmentsResponse(
            document_id=document.id,
            status="pending",
            items=[],
            total=0,
            offset=offset,
            limit=limit,
        )
    items, total = document_extraction_service.list_segments(
        db, extraction.id, offset=offset, limit=limit
    )
    return ExtractionSegmentsResponse(
        document_id=document.id,
        status=extraction.status,
        items=[TextSegmentResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )
