from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.document import DOCUMENT_CATEGORIES, Document
from app.models.topic import Topic
from app.schemas import DocumentUpdate
from app.services import syllabus_service
from app.services.file_validation import ValidatedFile
from app.services.storage_service import StorageBackend


def validate_category(category: str) -> str:
    cleaned = category.strip()
    if cleaned not in DOCUMENT_CATEGORIES:
        allowed = ", ".join(DOCUMENT_CATEGORIES)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid category '{cleaned}'. Allowed categories: {allowed}.",
        )
    return cleaned


def validate_associations(
    db: Session,
    subject_id: str,
    unit_id: str | None,
    topic_id: str | None,
) -> None:
    """Enforce subject -> unit -> topic integrity rules."""
    if topic_id and not unit_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A topic cannot be assigned without its parent unit.",
        )

    if unit_id:
        unit = syllabus_service.get_unit_for_subject(db, subject_id, unit_id)
        if unit is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Unit not found for this subject.",
            )

    if topic_id and unit_id:
        topic = syllabus_service.get_topic_for_unit(db, unit_id, topic_id)
        if topic is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Topic not found for this unit.",
            )


def create_document(
    db: Session,
    storage: StorageBackend,
    *,
    subject_id: str,
    title: str,
    category: str,
    description: str | None,
    unit_id: str | None,
    topic_id: str | None,
    validated_file: ValidatedFile,
    content: bytes,
) -> Document:
    """Save file to storage and persist metadata; clean up file on DB failure."""
    document_id = str(uuid4())
    storage_key = f"{subject_id}/{document_id}/{validated_file.safe_filename}"

    storage.save_bytes(storage_key, content)
    document = Document(
        id=document_id,
        subject_id=subject_id,
        unit_id=unit_id,
        topic_id=topic_id,
        title=title,
        original_filename=validated_file.original_filename,
        storage_key=storage_key,
        file_extension=validated_file.extension,
        mime_type=validated_file.mime_type,
        file_size=validated_file.size,
        category=category,
        description=description,
    )
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        storage.delete(storage_key)
        raise

    return document


def list_documents(
    db: Session,
    *,
    subject_id: str,
    category: str | None = None,
    unit_id: str | None = None,
    topic_id: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[list[Document], int]:
    """List documents for a subject with optional filtering and pagination."""
    conditions = [Document.subject_id == subject_id]
    if category:
        conditions.append(Document.category == category)
    if unit_id:
        conditions.append(Document.unit_id == unit_id)
    if topic_id:
        conditions.append(Document.topic_id == topic_id)

    total = (
        db.scalar(select(func.count()).select_from(Document).where(*conditions)) or 0
    )
    stmt = (
        select(Document)
        .where(*conditions)
        .order_by(Document.created_at.desc(), Document.id.asc())
        .offset(offset)
        .limit(limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total


def get_document_for_subject(
    db: Session, subject_id: str, document_id: str
) -> Document | None:
    """Return a document only if it belongs to the specified subject."""
    stmt = select(Document).where(
        Document.id == document_id,
        Document.subject_id == subject_id,
    )
    return db.scalar(stmt)


def update_document(
    db: Session,
    document: Document,
    payload: DocumentUpdate,
) -> Document:
    """Update document metadata and validate merged unit/topic associations."""
    updates = payload.model_dump(exclude_unset=True)

    new_unit_id = updates["unit_id"] if "unit_id" in updates else document.unit_id
    new_topic_id = updates["topic_id"] if "topic_id" in updates else document.topic_id

    # If caller clears unit_id without explicitly supplying topic_id, clear topic_id too.
    if "unit_id" in updates and new_unit_id is None and "topic_id" not in updates:
        new_topic_id = None

    validate_associations(db, document.subject_id, new_unit_id, new_topic_id)

    if "title" in updates and updates["title"] is not None:
        document.title = updates["title"]
    if "category" in updates and updates["category"] is not None:
        document.category = updates["category"]
    if "description" in updates:
        document.description = updates["description"]
    document.unit_id = new_unit_id
    document.topic_id = new_topic_id

    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def delete_document(
    db: Session,
    storage: StorageBackend,
    document: Document,
) -> None:
    """Remove FTS entries, delete metadata record, then remove physical file."""
    from app.services.document_chunking_service import delete_fts_for_document

    storage_key = document.storage_key
    delete_fts_for_document(db, document.id)
    db.delete(document)
    db.commit()
    storage.delete(storage_key)


def detach_documents_from_unit(db: Session, unit_id: str) -> None:
    """Clear unit_id/topic_id on documents before deleting a unit."""
    topic_ids_subquery = select(Topic.id).where(Topic.unit_id == unit_id)
    db.execute(
        update(Document)
        .where(
            (Document.unit_id == unit_id)
            | (Document.topic_id.in_(topic_ids_subquery))
        )
        .values(unit_id=None, topic_id=None)
    )
