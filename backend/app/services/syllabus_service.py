from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas import TopicCreate, TopicUpdate, UnitCreate, UnitUpdate


def _next_unit_position(db: Session, subject_id: str) -> int:
    max_pos = db.scalar(
        select(func.max(Unit.position)).where(Unit.subject_id == subject_id)
    )
    return 0 if max_pos is None else max_pos + 1


def _next_topic_position(db: Session, unit_id: str) -> int:
    max_pos = db.scalar(
        select(func.max(Topic.position)).where(Topic.unit_id == unit_id)
    )
    return 0 if max_pos is None else max_pos + 1


# --- Units ---


def list_units_by_subject(db: Session, subject_id: str) -> list[Unit]:
    """List units belonging to a subject in consistent position order."""
    stmt = (
        select(Unit)
        .where(Unit.subject_id == subject_id)
        .order_by(Unit.position.asc(), Unit.created_at.asc(), Unit.id.asc())
    )
    return list(db.scalars(stmt).all())


def get_unit_for_subject(
    db: Session, subject_id: str, unit_id: str
) -> Unit | None:
    """Return a unit only if it belongs to the specified subject."""
    stmt = select(Unit).where(
        Unit.id == unit_id,
        Unit.subject_id == subject_id,
    )
    return db.scalar(stmt)


def create_unit(db: Session, subject_id: str, payload: UnitCreate) -> Unit:
    """Create a unit under the given subject."""
    position = (
        payload.position
        if payload.position is not None
        else _next_unit_position(db, subject_id)
    )
    unit = Unit(
        subject_id=subject_id,
        title=payload.title,
        description=payload.description,
        position=position,
    )
    db.add(unit)
    db.commit()
    db.refresh(unit)
    return unit


def update_unit(db: Session, unit: Unit, payload: UnitUpdate) -> Unit:
    """Apply partial updates (including position) to a unit."""
    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        unit.title = updates["title"]
    if "description" in updates:
        unit.description = updates["description"]
    if "position" in updates and updates["position"] is not None:
        unit.position = updates["position"]

    db.add(unit)
    db.commit()
    db.refresh(unit)
    return unit


def delete_unit(db: Session, unit: Unit) -> None:
    """Detach linked documents, then delete a unit and cascade-delete its topics."""
    from app.services.document_service import detach_documents_from_unit

    detach_documents_from_unit(db, unit.id)
    db.delete(unit)
    db.commit()


# --- Topics ---


def list_topics_by_unit(db: Session, unit_id: str) -> list[Topic]:
    """List topics belonging to a unit in consistent position order."""
    stmt = (
        select(Topic)
        .where(Topic.unit_id == unit_id)
        .order_by(Topic.position.asc(), Topic.created_at.asc(), Topic.id.asc())
    )
    return list(db.scalars(stmt).all())


def get_topic_for_unit(
    db: Session, unit_id: str, topic_id: str
) -> Topic | None:
    """Return a topic only if it belongs to the specified unit."""
    stmt = select(Topic).where(
        Topic.id == topic_id,
        Topic.unit_id == unit_id,
    )
    return db.scalar(stmt)


def create_topic(db: Session, unit_id: str, payload: TopicCreate) -> Topic:
    """Create a topic under the given unit."""
    position = (
        payload.position
        if payload.position is not None
        else _next_topic_position(db, unit_id)
    )
    topic = Topic(
        unit_id=unit_id,
        title=payload.title,
        description=payload.description,
        position=position,
    )
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def update_topic(db: Session, topic: Topic, payload: TopicUpdate) -> Topic:
    """Apply partial updates (including position) to a topic."""
    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        topic.title = updates["title"]
    if "description" in updates:
        topic.description = updates["description"]
    if "position" in updates and updates["position"] is not None:
        topic.position = updates["position"]

    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def delete_topic(db: Session, topic: Topic) -> None:
    """Delete a topic."""
    db.delete(topic)
    db.commit()
