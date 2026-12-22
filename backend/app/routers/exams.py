from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.exam import ExamQuestion, ExamSession
from app.models.subject import Subject
from app.schemas import (
    AssistantStatusResponse,
    ExamAnswerSave,
    ExamPerformanceResponse,
    ExamQuestionView,
    ExamResultsResponse,
    ExamSessionCreate,
    ExamSessionDetailResponse,
    ExamSessionResponse,
    ExamTopicBreakdown,
)
from app.services import exam_service, subject_service
from app.services.ai import AIProvider, AIProviderError, get_ai_provider

router = APIRouter(prefix="/api/subjects/{subject_id}/exams", tags=["exam-mode"])

DbSession = Annotated[Session, Depends(get_db)]
Provider = Annotated[AIProvider, Depends(get_ai_provider)]


def _require_subject(db: Session, subject_id: str) -> Subject:
    subject = subject_service.get_subject_by_id(db, subject_id)
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found"
        )
    return subject


def _require_session(db: Session, subject_id: str, session_id: str) -> ExamSession:
    _require_subject(db, subject_id)
    session = exam_service.get_session_for_subject(
        db, subject_id=subject_id, session_id=session_id
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Exam session not found"
        )
    return session


def _require_question(session: ExamSession, question_id: str) -> ExamQuestion:
    for q in session.questions:
        if q.id == question_id:
            return q
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Question not found in this exam session",
    )


@router.get("/status", response_model=AssistantStatusResponse)
def get_exam_ai_status(
    subject_id: str, db: DbSession, provider: Provider
) -> AssistantStatusResponse:
    _require_subject(db, subject_id)
    return AssistantStatusResponse(
        subject_id=subject_id,
        provider=provider.provider_name,
        model=provider.model_name,
        configured=provider.is_configured(),
    )


@router.get("/performance", response_model=ExamPerformanceResponse)
def get_performance(subject_id: str, db: DbSession) -> ExamPerformanceResponse:
    _require_subject(db, subject_id)
    perf = exam_service.get_subject_performance(db, subject_id=subject_id)
    return ExamPerformanceResponse(**perf)


@router.post(
    "",
    response_model=ExamSessionDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_exam_session(
    subject_id: str,
    payload: ExamSessionCreate,
    db: DbSession,
    provider: Provider,
) -> ExamSessionDetailResponse:
    subject = _require_subject(db, subject_id)
    try:
        session = exam_service.generate_exam_session(
            db, subject=subject, payload=payload, provider=provider
        )
    except exam_service.ExamValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    hide_key = exam_service._hide_answer_keys(session)
    return ExamSessionDetailResponse(
        session=ExamSessionResponse(**exam_service.serialize_session(session)),
        questions=[
            ExamQuestionView(**exam_service.serialize_question(q, hide_key=hide_key))
            for q in session.questions
        ],
    )


@router.get("", response_model=list[ExamSessionResponse])
def list_exam_sessions(subject_id: str, db: DbSession) -> list[ExamSessionResponse]:
    _require_subject(db, subject_id)
    sessions = exam_service.list_sessions_for_subject(db, subject_id=subject_id)
    return [ExamSessionResponse(**exam_service.serialize_session(s)) for s in sessions]


@router.get("/{session_id}", response_model=ExamSessionDetailResponse)
def get_exam_session(
    subject_id: str, session_id: str, db: DbSession
) -> ExamSessionDetailResponse:
    session = _require_session(db, subject_id, session_id)
    hide_key = exam_service._hide_answer_keys(session)
    return ExamSessionDetailResponse(
        session=ExamSessionResponse(**exam_service.serialize_session(session)),
        questions=[
            ExamQuestionView(**exam_service.serialize_question(q, hide_key=hide_key))
            for q in session.questions
        ],
    )


@router.get("/{session_id}/questions", response_model=list[ExamQuestionView])
def get_exam_questions(
    subject_id: str, session_id: str, db: DbSession
) -> list[ExamQuestionView]:
    session = _require_session(db, subject_id, session_id)
    hide_key = exam_service._hide_answer_keys(session)
    return [
        ExamQuestionView(**exam_service.serialize_question(q, hide_key=hide_key))
        for q in session.questions
    ]


@router.post("/{session_id}/questions/{question_id}/answer")
def save_answer(
    subject_id: str,
    session_id: str,
    question_id: str,
    payload: ExamAnswerSave,
    db: DbSession,
) -> dict:
    session = _require_session(db, subject_id, session_id)
    question = _require_question(session, question_id)
    try:
        answer = exam_service.save_student_answer(
            db,
            session=session,
            question=question,
            student_answer=payload.student_answer,
        )
    except exam_service.ExamConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return {
        "id": answer.id,
        "question_id": question.id,
        "student_answer": answer.student_answer,
        "submitted_at": answer.submitted_at,
    }


@router.post(
    "/{session_id}/questions/{question_id}/evaluate",
    response_model=ExamQuestionView,
)
def evaluate_practice_answer(
    subject_id: str,
    session_id: str,
    question_id: str,
    payload: ExamAnswerSave,
    db: DbSession,
    provider: Provider,
) -> ExamQuestionView:
    session = _require_session(db, subject_id, session_id)
    question = _require_question(session, question_id)
    try:
        evaluated_q = exam_service.evaluate_single_question(
            db,
            session=session,
            question=question,
            student_answer=payload.student_answer,
            provider=provider,
        )
    except exam_service.ExamConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    return ExamQuestionView(**exam_service.serialize_question(evaluated_q, hide_key=False))


@router.post("/{session_id}/submit", response_model=ExamResultsResponse)
def submit_exam(
    subject_id: str,
    session_id: str,
    db: DbSession,
    provider: Provider,
) -> ExamResultsResponse:
    session = _require_session(db, subject_id, session_id)
    try:
        evaluated = exam_service.submit_and_evaluate_session(
            db, session=session, provider=provider
        )
    except exam_service.ExamConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    s_data = exam_service.serialize_session(evaluated)
    return ExamResultsResponse(
        session=ExamSessionResponse(**s_data),
        marks_obtained=s_data["marks_obtained"] or 0.0,
        total_marks=s_data["total_marks"],
        percentage=s_data["percentage"] or 0.0,
        questions=[
            ExamQuestionView(**exam_service.serialize_question(q, hide_key=False))
            for q in evaluated.questions
        ],
        topic_breakdown=[
            ExamTopicBreakdown(**t)
            for t in exam_service.build_topic_breakdown(evaluated.questions)
        ],
        disclaimer=exam_service.EVAL_DISCLAIMER,
    )


@router.get("/{session_id}/results", response_model=ExamResultsResponse)
def get_exam_results(
    subject_id: str, session_id: str, db: DbSession
) -> ExamResultsResponse:
    session = _require_session(db, subject_id, session_id)
    if session.mode == "Mock Exam" and session.status == "In Progress":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Results are hidden until the Mock Exam is submitted.",
        )
    s_data = exam_service.serialize_session(session)
    return ExamResultsResponse(
        session=ExamSessionResponse(**s_data),
        marks_obtained=s_data["marks_obtained"] or 0.0,
        total_marks=s_data["total_marks"],
        percentage=s_data["percentage"] or 0.0,
        questions=[
            ExamQuestionView(**exam_service.serialize_question(q, hide_key=False))
            for q in session.questions
        ],
        topic_breakdown=[
            ExamTopicBreakdown(**t)
            for t in exam_service.build_topic_breakdown(session.questions)
        ],
        disclaimer=exam_service.EVAL_DISCLAIMER,
    )


@router.post("/{session_id}/abandon", response_model=ExamSessionResponse)
def abandon_exam(
    subject_id: str, session_id: str, db: DbSession
) -> ExamSessionResponse:
    session = _require_session(db, subject_id, session_id)
    try:
        updated = exam_service.abandon_session(db, session)
    except exam_service.ExamConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    return ExamSessionResponse(**exam_service.serialize_session(updated))


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(subject_id: str, session_id: str, db: DbSession) -> Response:
    session = _require_session(db, subject_id, session_id)
    exam_service.delete_session(db, session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
