from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.task import AcademicTask
from app.schemas import TaskCreateBase, TaskUpdate


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_utc() -> date:
    return datetime.now(timezone.utc).date()


def classify_urgency(task: AcademicTask, today: date | None = None) -> str:
    """Classify task urgency relative to UTC calendar date."""
    ref = today if today is not None else _today_utc()
    if task.status == "Completed":
        return "completed"
    if task.due_date < ref:
        return "overdue"
    if task.due_date == ref:
        return "due_today"
    if (task.due_date - ref).days <= 3:
        return "approaching"
    return "upcoming"


def serialize_task(task: AcademicTask, today: date | None = None) -> dict[str, Any]:
    return {
        "id": task.id,
        "subject_id": task.subject_id,
        "subject_name": task.subject.name if task.subject else "Unknown",
        "title": task.title,
        "description": task.description,
        "task_type": task.task_type,
        "due_date": task.due_date,
        "due_time": task.due_time,
        "status": task.status,
        "priority": task.priority,
        "urgency": classify_urgency(task, today),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "completed_at": task.completed_at,
    }


def create_task(
    db: Session, *, subject_id: str, payload: TaskCreateBase
) -> AcademicTask:
    completed_at = _utc_now() if payload.status == "Completed" else None
    task = AcademicTask(
        subject_id=subject_id,
        title=payload.title,
        description=payload.description,
        task_type=payload.task_type,
        due_date=payload.due_date,
        due_time=payload.due_time,
        status=payload.status,
        priority=payload.priority,
        completed_at=completed_at,
    )
    db.add(task)
    db.commit()
    return get_task_by_id(db, task.id)  # type: ignore[return-value]


def get_task_by_id(db: Session, task_id: str) -> AcademicTask | None:
    stmt = (
        select(AcademicTask)
        .options(joinedload(AcademicTask.subject))
        .where(AcademicTask.id == task_id)
    )
    return db.scalar(stmt)


def list_tasks(
    db: Session,
    *,
    subject_id: str | None = None,
    task_type: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
) -> list[AcademicTask]:
    stmt = select(AcademicTask).options(joinedload(AcademicTask.subject))

    if subject_id:
        stmt = stmt.where(AcademicTask.subject_id == subject_id)
    if task_type:
        stmt = stmt.where(AcademicTask.task_type == task_type)
    if status:
        stmt = stmt.where(AcademicTask.status == status)
    if priority:
        stmt = stmt.where(AcademicTask.priority == priority)
    if due_from:
        stmt = stmt.where(AcademicTask.due_date >= due_from)
    if due_to:
        stmt = stmt.where(AcademicTask.due_date <= due_to)

    stmt = stmt.order_by(
        AcademicTask.due_date.asc(),
        AcademicTask.due_time.asc().nulls_last(),
        AcademicTask.created_at.asc(),
    )
    return list(db.scalars(stmt).all())


def list_upcoming_tasks(
    db: Session,
    *,
    days: int = 14,
    subject_id: str | None = None,
    today: date | None = None,
) -> list[AcademicTask]:
    ref = today if today is not None else _today_utc()
    end_date = ref + timedelta(days=days)
    stmt = (
        select(AcademicTask)
        .options(joinedload(AcademicTask.subject))
        .where(
            AcademicTask.status != "Completed",
            AcademicTask.due_date >= ref,
            AcademicTask.due_date <= end_date,
        )
    )
    if subject_id:
        stmt = stmt.where(AcademicTask.subject_id == subject_id)
    stmt = stmt.order_by(
        AcademicTask.due_date.asc(),
        AcademicTask.due_time.asc().nulls_last(),
    )
    return list(db.scalars(stmt).all())


def list_overdue_tasks(
    db: Session,
    *,
    subject_id: str | None = None,
    today: date | None = None,
) -> list[AcademicTask]:
    ref = today if today is not None else _today_utc()
    stmt = (
        select(AcademicTask)
        .options(joinedload(AcademicTask.subject))
        .where(
            AcademicTask.status != "Completed",
            AcademicTask.due_date < ref,
        )
    )
    if subject_id:
        stmt = stmt.where(AcademicTask.subject_id == subject_id)
    stmt = stmt.order_by(
        AcademicTask.due_date.asc(),
        AcademicTask.due_time.asc().nulls_last(),
    )
    return list(db.scalars(stmt).all())


def get_planner_summary(
    db: Session, *, next_limit: int = 5, today: date | None = None
) -> dict[str, Any]:
    ref = today if today is not None else _today_utc()
    all_tasks = list_tasks(db)

    active = [t for t in all_tasks if t.status != "Completed"]
    completed = [t for t in all_tasks if t.status == "Completed"]
    overdue = [t for t in active if t.due_date < ref]
    upcoming = [t for t in active if t.due_date >= ref]
    approaching = [t for t in active if ref <= t.due_date <= ref + timedelta(days=3)]

    return {
        "total_active": len(active),
        "upcoming_count": len(upcoming),
        "approaching_count": len(approaching),
        "overdue_count": len(overdue),
        "completed_count": len(completed),
        "next_upcoming": [serialize_task(t, ref) for t in upcoming[:next_limit]],
    }


def update_task(
    db: Session, task: AcademicTask, payload: TaskUpdate
) -> AcademicTask:
    updates = payload.model_dump(exclude_unset=True)
    for field in ("subject_id", "title", "task_type", "due_date", "status", "priority"):
        if field in updates and updates[field] is not None:
            setattr(task, field, updates[field])
    if "description" in updates:
        task.description = updates["description"]
    if "due_time" in updates:
        task.due_time = updates["due_time"]

    if "status" in updates and updates["status"] is not None:
        if updates["status"] == "Completed":
            if task.completed_at is None:
                task.completed_at = _utc_now()
        else:
            task.completed_at = None

    db.add(task)
    db.commit()
    return get_task_by_id(db, task.id)  # type: ignore[return-value]


def delete_task(db: Session, task: AcademicTask) -> None:
    db.delete(task)
    db.commit()
