from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.conversation import Conversation
from app.models.subject import Subject
from app.schemas import (
    AskResponse,
    AssistantStatusResponse,
    CitationItem,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationMessageCreate,
    ConversationMessageResponse,
    ConversationResponse,
)
from app.services import study_assistant_service, subject_service
from app.services.ai import AIProvider, AIProviderError, get_ai_provider

router = APIRouter(prefix="/api/subjects/{subject_id}", tags=["study-assistant"])

DbSession = Annotated[Session, Depends(get_db)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]


def _require_subject(db: Session, subject_id: str) -> Subject:
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )
    return subject


def _require_conversation(
    db: Session, subject_id: str, conversation_id: str
) -> Conversation:
    _require_subject(db, subject_id)
    conversation = study_assistant_service.get_conversation_for_subject(
        db, subject_id=subject_id, conversation_id=conversation_id
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    return conversation


@router.get("/assistant/status", response_model=AssistantStatusResponse)
def get_assistant_status(
    subject_id: str, db: DbSession, provider: Provider
) -> AssistantStatusResponse:
    """Return non-sensitive AI provider configuration status."""
    _require_subject(db, subject_id)
    return AssistantStatusResponse(
        subject_id=subject_id,
        provider=provider.provider_name,
        model=provider.model_name,
        configured=provider.is_configured(),
    )


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    subject_id: str, payload: ConversationCreate, db: DbSession
) -> ConversationResponse:
    """Create a new Study Assistant conversation under a subject."""
    _require_subject(db, subject_id)
    conversation = study_assistant_service.create_conversation(
        db, subject_id=subject_id, title=payload.title
    )
    return ConversationResponse.model_validate(conversation)


@router.get("/conversations", response_model=list[ConversationResponse])
def list_conversations(
    subject_id: str, db: DbSession
) -> list[ConversationResponse]:
    """List conversations belonging to a subject."""
    _require_subject(db, subject_id)
    items = study_assistant_service.list_conversations(db, subject_id=subject_id)
    return [ConversationResponse.model_validate(item) for item in items]


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_conversation(
    subject_id: str, conversation_id: str, db: DbSession
) -> ConversationDetailResponse:
    """Retrieve a conversation and its ordered messages with citations."""
    conversation = _require_conversation(db, subject_id, conversation_id)
    messages = study_assistant_service.get_messages(
        db, conversation_id=conversation.id
    )
    return ConversationDetailResponse(
        conversation=ConversationResponse.model_validate(conversation),
        messages=[
            ConversationMessageResponse(
                **study_assistant_service.serialize_message(m)
            )
            for m in messages
        ],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AskResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    subject_id: str,
    conversation_id: str,
    payload: ConversationMessageCreate,
    db: DbSession,
    provider: Provider,
) -> AskResponse:
    """Submit a student question and receive a subject-grounded AI response."""
    subject = _require_subject(db, subject_id)
    conversation = study_assistant_service.get_conversation_for_subject(
        db, subject_id=subject_id, conversation_id=conversation_id
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    try:
        user_msg, assistant_msg, citations = (
            study_assistant_service.ask_in_conversation(
                db,
                provider,
                subject_id=subject_id,
                subject_name=subject.name,
                conversation=conversation,
                question=payload.content,
            )
        )
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=f"{exc.code}: {exc.message}",
        ) from exc

    return AskResponse(
        user_message=ConversationMessageResponse(
            **study_assistant_service.serialize_message(user_msg)
        ),
        assistant_message=ConversationMessageResponse(
            **study_assistant_service.serialize_message(assistant_msg)
        ),
        citations=[CitationItem(**c) for c in citations],
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_conversation(
    subject_id: str, conversation_id: str, db: DbSession
) -> Response:
    """Delete a conversation and its messages."""
    conversation = _require_conversation(db, subject_id, conversation_id)
    study_assistant_service.delete_conversation(db, conversation)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
