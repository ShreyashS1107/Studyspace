from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.task import AcademicTask
from app.schemas import (
    PlannerSummaryResponse,
    TaskCreate,
    TaskCreateBase,
    TaskPriority,
    TaskResponse,
    TaskStatus,
    TaskType,
    TaskUpdate,
)
from app.services import planner_service, subject_service

router = APIRouter(tags=["planner"])

DbSession = Annotated[Session, Depends(get_db)]


def _require_subject(db: Session, subject_id: str) -> None:
    if subject_service.get_subject_by_id(db, subject_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subject not found",
        )


def _require_task(db: Session, task_id: str) -> AcademicTask:
    task = planner_service.get_task_by_id(db, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found",
        )
    return task


@router.get("/api/planner/summary", response_model=PlannerSummaryResponse)
def get_planner_summary(
    db: DbSession,
    next_limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> PlannerSummaryResponse:
    """Return real database counts and next upcoming deadlines."""
    summary = planner_service.get_planner_summary(db, next_limit=next_limit)
    return PlannerSummaryResponse(**summary)


@router.get("/api/planner/tasks/upcoming", response_model=list[TaskResponse])
def get_upcoming_tasks(
    db: DbSession,
    days: Annotated[int, Query(ge=1, le=365)] = 14,
    subject_id: Annotated[str | None, Query()] = None,
) -> list[TaskResponse]:
    """List upcoming non-completed tasks within the next N days."""
    if subject_id:
        _require_subject(db, subject_id)
    tasks = planner_service.list_upcoming_tasks(db, days=days, subject_id=subject_id)
    return [TaskResponse(**planner_service.serialize_task(t)) for t in tasks]


@router.get("/api/planner/tasks/overdue", response_model=list[TaskResponse])
def get_overdue_tasks(
    db: DbSession,
    subject_id: Annotated[str | None, Query()] = None,
) -> list[TaskResponse]:
    """List overdue non-completed tasks."""
    if subject_id:
        _require_subject(db, subject_id)
    tasks = planner_service.list_overdue_tasks(db, subject_id=subject_id)
    return [TaskResponse(**planner_service.serialize_task(t)) for t in tasks]


@router.post(
    "/api/planner/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_task(payload: TaskCreate, db: DbSession) -> TaskResponse:
    """Create a task linked to an existing subject."""
    _require_subject(db, payload.subject_id)
    task = planner_service.create_task(
        db, subject_id=payload.subject_id, payload=payload
    )
    return TaskResponse(**planner_service.serialize_task(task))


@router.get("/api/planner/tasks", response_model=list[TaskResponse])
def list_tasks(
    db: DbSession,
    subject_id: Annotated[str | None, Query()] = None,
    task_type: Annotated[TaskType | None, Query()] = None,
    task_status: Annotated[TaskStatus | None, Query(alias="status")] = None,
    priority: Annotated[TaskPriority | None, Query()] = None,
    due_from: Annotated[date | None, Query()] = None,
    due_to: Annotated[date | None, Query()] = None,
) -> list[TaskResponse]:
    """List academic tasks with optional filtering and deterministic sorting."""
    if subject_id:
        _require_subject(db, subject_id)
    if due_from and due_to and due_from > due_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="due_from must be on or before due_to.",
        )
    tasks = planner_service.list_tasks(
        db,
        subject_id=subject_id,
        task_type=task_type,
        status=task_status,
        priority=priority,
        due_from=due_from,
        due_to=due_to,
    )
    return [TaskResponse(**planner_service.serialize_task(t)) for t in tasks]


@router.get("/api/planner/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str, db: DbSession) -> TaskResponse:
    task = _require_task(db, task_id)
    return TaskResponse(**planner_service.serialize_task(task))


@router.patch("/api/planner/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: str, payload: TaskUpdate, db: DbSession
) -> TaskResponse:
    task = _require_task(db, task_id)
    if payload.subject_id is not None:
        _require_subject(db, payload.subject_id)
    updated = planner_service.update_task(db, task, payload)
    return TaskResponse(**planner_service.serialize_task(updated))


@router.delete("/api/planner/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: str, db: DbSession) -> Response:
    task = _require_task(db, task_id)
    planner_service.delete_task(db, task)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Subject-scoped convenience endpoints ---


@router.get("/api/subjects/{subject_id}/tasks", response_model=list[TaskResponse])
def list_subject_tasks(subject_id: str, db: DbSession) -> list[TaskResponse]:
    _require_subject(db, subject_id)
    tasks = planner_service.list_tasks(db, subject_id=subject_id)
    return [TaskResponse(**planner_service.serialize_task(t)) for t in tasks]


@router.post(
    "/api/subjects/{subject_id}/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_subject_task(
    subject_id: str, payload: TaskCreateBase, db: DbSession
) -> TaskResponse:
    _require_subject(db, subject_id)
    task = planner_service.create_task(
        db, subject_id=subject_id, payload=payload
    )
    return TaskResponse(**planner_service.serialize_task(task))
