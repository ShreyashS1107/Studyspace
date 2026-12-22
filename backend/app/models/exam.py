import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

EXAM_MODES = ("Practice", "Mock Exam")
EXAM_SCOPE_TYPES = ("topic", "unit", "full_syllabus")
EXAM_DIFFICULTIES = ("Easy", "Medium", "Hard", "Mixed")
QUESTION_TYPES = ("MCQ", "Short Answer", "Long Answer")
SESSION_STATUSES = ("In Progress", "Submitted", "Evaluated", "Abandoned")
GROUNDING_TYPES = ("material_grounded", "supplementary")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class ExamSession(Base):
    __tablename__ = "exam_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    subject_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(20), nullable=False)
    scope_unit_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("units.id", ondelete="SET NULL"),
        nullable=True,
    )
    scope_topic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("topics.id", ondelete="SET NULL"),
        nullable=True,
    )
    scope_label: Mapped[str] = mapped_column(String(250), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    question_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_marks: Mapped[float] = mapped_column(Float, nullable=False)
    time_limit_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="In Progress"
    )
    material_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    subject = relationship("Subject")
    questions: Mapped[list["ExamQuestion"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ExamQuestion.question_order",
    )


class ExamQuestion(Base):
    __tablename__ = "exam_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("exam_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_order: Mapped[int] = mapped_column(Integer, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    question_type: Mapped[str] = mapped_column(String(30), nullable=False)
    options_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    marks: Mapped[float] = mapped_column(Float, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    grounding_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="material_grounded"
    )
    expected_answer: Mapped[str] = mapped_column(Text, nullable=False)
    marking_rubric: Mapped[str] = mapped_column(Text, nullable=False)
    source_references_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    unit_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("units.id", ondelete="SET NULL"),
        nullable=True,
    )
    topic_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("topics.id", ondelete="SET NULL"),
        nullable=True,
    )
    topic_label: Mapped[str | None] = mapped_column(String(200), nullable=True)

    session: Mapped[ExamSession] = relationship(back_populates="questions")
    answer: Mapped["ExamAnswer | None"] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        uselist=False,
    )


class ExamAnswer(Base):
    __tablename__ = "exam_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    question_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("exam_questions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    student_answer: Mapped[str] = mapped_column(Text, nullable=False)
    marks_awarded: Mapped[float | None] = mapped_column(Float, nullable=True)
    evaluation_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_key_points_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    suggested_improvements: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    question: Mapped[ExamQuestion] = relationship(back_populates="answer")
