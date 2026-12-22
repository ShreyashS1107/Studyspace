import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

RESOURCE_TYPES = (
    "concept_explanation",
    "flowchart",
    "concept_diagram",
    "mind_map",
    "flashcards",
)
COMPLEXITY_LEVELS = ("simple", "standard", "detailed")
REVIEW_STATUSES = ("new", "understood", "needs_revision")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class LearningResource(Base):
    __tablename__ = "learning_resources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    subject_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("subjects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    complexity: Mapped[str] = mapped_column(
        String(20), nullable=False, default="standard"
    )
    scope_label: Mapped[str] = mapped_column(String(250), nullable=False)
    content_json: Mapped[str] = mapped_column(Text, nullable=False)
    source_references_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]"
    )
    grounding_type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="material_grounded"
    )
    material_notice: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    flashcard_progress: Mapped[list["FlashcardProgress"]] = relationship(
        back_populates="resource",
        cascade="all, delete-orphan",
    )


class FlashcardProgress(Base):
    __tablename__ = "flashcard_progress"
    __table_args__ = (
        UniqueConstraint("resource_id", "card_id", name="uq_flashcard_resource_card"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    resource_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("learning_resources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    card_id: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="new"
    )
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )

    resource: Mapped[LearningResource] = relationship(
        back_populates="flashcard_progress"
    )
