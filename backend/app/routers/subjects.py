from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    SubjectCreate,
    SubjectListResponse,
    SubjectResponse,
    SubjectUpdate,
)
from app.services import subject_service
from app.services.storage_service import StorageBackend, get_storage

router = APIRouter(prefix="/api/subjects", tags=["subjects"])

DbSession = Annotated[Session, Depends(get_db)]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.post(
    "",
    response_model=SubjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_subject(payload: SubjectCreate, db: DbSession) -> SubjectResponse:
    """Create a new subject."""
    subject = subject_service.create_subject(db, payload)
    return SubjectResponse.model_validate(subject)


@router.get("", response_model=SubjectListResponse)
def list_subjects(
    db: DbSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> SubjectListResponse:
    """List subjects with pagination."""
    items, total = subject_service.list_subjects(db, offset=offset, limit=limit)
    return SubjectListResponse(
        items=[SubjectResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{subject_id}", response_model=SubjectResponse)
def get_subject(subject_id: str, db: DbSession) -> SubjectResponse:
    """Retrieve a single subject by ID."""
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )
    return SubjectResponse.model_validate(subject)


@router.patch("/{subject_id}", response_model=SubjectResponse)
def update_subject(
    subject_id: str, payload: SubjectUpdate, db: DbSession
) -> SubjectResponse:
    """Update a subject's name and/or description."""
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )
    updated = subject_service.update_subject(db, subject, payload)
    return SubjectResponse.model_validate(updated)


@router.delete("/{subject_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subject(
    subject_id: str, db: DbSession, storage: Storage
) -> Response:
    """Delete a subject by ID and remove its stored upload directory."""
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )
    subject_service.delete_subject(db, subject)
    storage.delete_subject_dir(subject_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
