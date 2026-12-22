from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.learning import LearningResource
from app.models.subject import Subject
from app.schemas import (
    AssistantStatusResponse,
    FlashcardProgressItem,
    FlashcardProgressUpdate,
    LearningResourceCreate,
    LearningResourceResponse,
    LearningResourceSummary,
    LearningResourceType,
)
from app.services import subject_service, visual_learning_service
from app.services.ai import AIProvider, AIProviderError, get_ai_provider

router = APIRouter(prefix="/api/subjects/{subject_id}/learning", tags=["visual-learning"])

DbSession = Annotated[Session, Depends(get_db)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]


def _require_subject(db: Session, subject_id: str) -> Subject:
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found"
        )
    return subject


def _require_resource(
    db: Session, subject_id: str, resource_id: str
) -> LearningResource:
    _require_subject(db, subject_id)
    resource = visual_learning_service.get_resource_for_subject(
        db, subject_id=subject_id, resource_id=resource_id
    )
    if resource is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Learning resource not found"
        )
    return resource


@router.get("/status", response_model=AssistantStatusResponse)
def get_learning_ai_status(
    subject_id: str, db: DbSession, provider: Provider
) -> AssistantStatusResponse:
    _require_subject(db, subject_id)
    return AssistantStatusResponse(
        subject_id=subject_id,
        provider=provider.provider_name,
        model=provider.model_name,
        configured=provider.is_configured(),
    )


@router.post(
    "/resources",
    response_model=LearningResourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_learning_resource(
    subject_id: str,
    payload: LearningResourceCreate,
    db: DbSession,
    provider: Provider,
) -> LearningResourceResponse:
    subject = _require_subject(db, subject_id)
    try:
        resource = visual_learning_service.generate_learning_resource(
            db, subject=subject, payload=payload, provider=provider
        )
    except visual_learning_service.LearningValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return LearningResourceResponse(
        **visual_learning_service.serialize_resource(resource)
    )


@router.get("/resources", response_model=list[LearningResourceSummary])
def list_learning_resources(
    subject_id: str,
    db: DbSession,
    resource_type: Annotated[LearningResourceType | None, Query()] = None,
    unit_id: Annotated[str | None, Query()] = None,
    topic_id: Annotated[str | None, Query()] = None,
) -> list[LearningResourceSummary]:
    _require_subject(db, subject_id)
    items = visual_learning_service.list_resources_for_subject(
        db,
        subject_id=subject_id,
        resource_type=resource_type,
        unit_id=unit_id,
        topic_id=topic_id,
    )
    return [
        LearningResourceSummary(**visual_learning_service.serialize_summary(r))
        for r in items
    ]


@router.get("/resources/{resource_id}", response_model=LearningResourceResponse)
def get_learning_resource(
    subject_id: str, resource_id: str, db: DbSession
) -> LearningResourceResponse:
    resource = _require_resource(db, subject_id, resource_id)
    return LearningResourceResponse(
        **visual_learning_service.serialize_resource(resource)
    )


@router.delete("/resources/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_learning_resource(
    subject_id: str, resource_id: str, db: DbSession
) -> Response:
    resource = _require_resource(db, subject_id, resource_id)
    visual_learning_service.delete_resource(db, resource)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/resources/{resource_id}/flashcards/progress",
    response_model=dict[str, FlashcardProgressItem],
)
def get_flashcard_progress(
    subject_id: str, resource_id: str, db: DbSession
) -> dict[str, FlashcardProgressItem]:
    resource = _require_resource(db, subject_id, resource_id)
    if resource.resource_type != "flashcards":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resource is not a flashcard set.",
        )
    data = visual_learning_service.serialize_resource(resource)
    return {
        k: FlashcardProgressItem(**v)
        for k, v in data["flashcard_progress"].items()
    }


@router.post(
    "/resources/{resource_id}/flashcards/{card_id}/progress",
    response_model=FlashcardProgressItem,
)
def update_flashcard_progress(
    subject_id: str,
    resource_id: str,
    card_id: str,
    payload: FlashcardProgressUpdate,
    db: DbSession,
) -> FlashcardProgressItem:
    resource = _require_resource(db, subject_id, resource_id)
    try:
        prog = visual_learning_service.update_flashcard_progress(
            db,
            resource=resource,
            card_id=card_id,
            review_status=payload.review_status,
        )
    except visual_learning_service.LearningValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return FlashcardProgressItem(
        card_id=prog.card_id,
        review_status=prog.review_status,
        review_count=prog.review_count,
        last_reviewed_at=prog.last_reviewed_at,
    )
