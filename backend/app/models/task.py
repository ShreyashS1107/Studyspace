from datetime import date, datetime, timezone
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.subject import Subject

TASK_TYPES: tuple[str, ...] = (
    "Assignment",
    "Test",
    "Exam",
    "Study Task",
    "Project",
    "Other",
)

TASK_STATUSES: tuple[str, ...] = (
    "Pending",
    "In Progress",
    "Completed",
)

TASK_PRIORITIES: tuple[str, ...] = (
    "Low",
    "Medium",
    "High",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AcademicTask(Base):
    """Subject-scoped academic task (assignment, test, exam, study task, etc.)."""

    __tablename__ = "academic_tasks"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    subject_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    due_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    due_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="Pending",
        index=True,
    )
    priority: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="Medium",
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    subject: Mapped["Subject"] = relationship()
