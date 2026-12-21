from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.subject import Subject
from app.models.topic import Topic
from app.models.unit import Unit
from app.schemas import (
    TopicCreate,
    TopicResponse,
    TopicUpdate,
    UnitCreate,
    UnitResponse,
    UnitUpdate,
)
from app.services import subject_service, syllabus_service

router = APIRouter(prefix="/api/subjects/{subject_id}", tags=["syllabus"])

DbSession = Annotated[Session, Depends(get_db)]


def _require_subject(db: Session, subject_id: str) -> Subject:
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )
    return subject


def _require_unit(db: Session, subject_id: str, unit_id: str) -> Unit:
    _require_subject(db, subject_id)
    unit = syllabus_service.get_unit_for_subject(db, subject_id, unit_id)
    if unit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Unit not found",
        )
    return unit


def _require_topic(
    db: Session, subject_id: str, unit_id: str, topic_id: str
) -> Topic:
    _require_unit(db, subject_id, unit_id)
    topic = syllabus_service.get_topic_for_unit(db, unit_id, topic_id)
    if topic is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic not found",
        )
    return topic


# --- Units ---


@router.post(
    "/units",
    response_model=UnitResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_unit(
    subject_id: str, payload: UnitCreate, db: DbSession
) -> UnitResponse:
    """Create a unit under a subject."""
    _require_subject(db, subject_id)
    unit = syllabus_service.create_unit(db, subject_id, payload)
    return UnitResponse.model_validate(unit)


@router.get("/units", response_model=list[UnitResponse])
def list_units(subject_id: str, db: DbSession) -> list[UnitResponse]:
    """List units belonging to a subject."""
    _require_subject(db, subject_id)
    units = syllabus_service.list_units_by_subject(db, subject_id)
    return [UnitResponse.model_validate(unit) for unit in units]


@router.get("/units/{unit_id}", response_model=UnitResponse)
def get_unit(subject_id: str, unit_id: str, db: DbSession) -> UnitResponse:
    """Retrieve a single unit scoped to its subject."""
    unit = _require_unit(db, subject_id, unit_id)
    return UnitResponse.model_validate(unit)


@router.patch("/units/{unit_id}", response_model=UnitResponse)
def update_unit(
    subject_id: str, unit_id: str, payload: UnitUpdate, db: DbSession
) -> UnitResponse:
    """Update a unit's title, description, or position."""
    unit = _require_unit(db, subject_id, unit_id)
    updated = syllabus_service.update_unit(db, unit, payload)
    return UnitResponse.model_validate(updated)


@router.delete("/units/{unit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_unit(subject_id: str, unit_id: str, db: DbSession) -> Response:
    """Delete a unit and its topics."""
    unit = _require_unit(db, subject_id, unit_id)
    syllabus_service.delete_unit(db, unit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Topics ---


@router.post(
    "/units/{unit_id}/topics",
    response_model=TopicResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_topic(
    subject_id: str, unit_id: str, payload: TopicCreate, db: DbSession
) -> TopicResponse:
    """Create a topic under a unit."""
    _require_unit(db, subject_id, unit_id)
    topic = syllabus_service.create_topic(db, unit_id, payload)
    return TopicResponse.model_validate(topic)


@router.get("/units/{unit_id}/topics", response_model=list[TopicResponse])
def list_topics(
    subject_id: str, unit_id: str, db: DbSession
) -> list[TopicResponse]:
    """List topics belonging to a unit."""
    _require_unit(db, subject_id, unit_id)
    topics = syllabus_service.list_topics_by_unit(db, unit_id)
    return [TopicResponse.model_validate(topic) for topic in topics]


@router.get("/units/{unit_id}/topics/{topic_id}", response_model=TopicResponse)
def get_topic(
    subject_id: str, unit_id: str, topic_id: str, db: DbSession
) -> TopicResponse:
    """Retrieve a single topic scoped to its subject and unit."""
    topic = _require_topic(db, subject_id, unit_id, topic_id)
    return TopicResponse.model_validate(topic)


@router.patch("/units/{unit_id}/topics/{topic_id}", response_model=TopicResponse)
def update_topic(
    subject_id: str,
    unit_id: str,
    topic_id: str,
    payload: TopicUpdate,
    db: DbSession,
) -> TopicResponse:
    """Update a topic's title, description, or position."""
    topic = _require_topic(db, subject_id, unit_id, topic_id)
    updated = syllabus_service.update_topic(db, topic, payload)
    return TopicResponse.model_validate(updated)


@router.delete(
    "/units/{unit_id}/topics/{topic_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_topic(
    subject_id: str, unit_id: str, topic_id: str, db: DbSession
) -> Response:
    """Delete a topic."""
    topic = _require_topic(db, subject_id, unit_id, topic_id)
    syllabus_service.delete_topic(db, topic)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
