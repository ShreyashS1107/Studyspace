from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.subject import Subject
from app.schemas import SubjectCreate, SubjectUpdate


def create_subject(db: Session, payload: SubjectCreate) -> Subject:
    """Persist a new subject record."""
    subject = Subject(name=payload.name, description=payload.description)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


def list_subjects(
    db: Session, *, offset: int = 0, limit: int = 50
) -> tuple[list[Subject], int]:
    """Return a paginated list of subjects and the total record count."""
    total = db.scalar(select(func.count()).select_from(Subject)) or 0
    stmt = (
        select(Subject)
        .order_by(Subject.created_at.desc(), Subject.id.asc())
        .offset(offset)
        .limit(limit)
    )
    items = list(db.scalars(stmt).all())
    return items, total


def get_subject_by_id(db: Session, subject_id: str) -> Subject | None:
    """Fetch a single subject by its stable ID."""
    return db.get(Subject, subject_id)


def update_subject(
    db: Session, subject: Subject, payload: SubjectUpdate
) -> Subject:
    """Apply partial updates to an existing subject record."""
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] is not None:
        subject.name = updates["name"]
    if "description" in updates:
        subject.description = updates["description"]

    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


def delete_subject(db: Session, subject: Subject) -> None:
    """Remove FTS entries and delete an existing subject record."""
    from app.services.document_chunking_service import delete_fts_for_subject

    delete_fts_for_subject(db, subject.id)
    db.delete(subject)
    db.commit()
