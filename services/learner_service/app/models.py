from datetime import datetime
from uuid import UUID, uuid4

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import DateTime, ForeignKey, Index, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class StudentConceptMastery(Base, TimestampMixin):
    __tablename__ = "student_concept_mastery"

    student_id: Mapped[UUID] = mapped_column(primary_key=True)
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    concept_key: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    snapshot: Mapped[dict] = mapped_column(JSONB)
    embedding: Mapped[list | None] = mapped_column(VECTOR())
    encoder: Mapped[str | None] = mapped_column(Text)


class LearningEvent(Base, TimestampMixin):
    __tablename__ = "learning_events"
    __table_args__ = (UniqueConstraint("trace_id", "trace_seq", name="uq_learning_trace_step"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), index=True,
    )
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    scene_id: Mapped[UUID] = mapped_column(ForeignKey("scenes.id", ondelete="CASCADE"))
    student_id: Mapped[UUID]
    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"))
    trace_seq: Mapped[int] = mapped_column(server_default="100")
    concept_key: Mapped[str]
    kind: Mapped[str]
    score: Mapped[float]
    detail: Mapped[dict] = mapped_column(JSONB)


class ProjectSubmission(Base, TimestampMixin):
    __tablename__ = "project_submissions"

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), primary_key=True,
    )
    scene_id: Mapped[UUID] = mapped_column(ForeignKey("scenes.id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[str] = mapped_column(primary_key=True)
    revision: Mapped[int]
    content: Mapped[str]
    assessment: Mapped[dict] = mapped_column(JSONB)
    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"))


class ReviewCard(Base, TimestampMixin):
    __tablename__ = "review_cards"
    __table_args__ = (Index("review_cards_event", "event_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("learning_events.id", ondelete="CASCADE"))
    content: Mapped[dict] = mapped_column(JSONB)
    choice: Mapped[int | None]
    correct: Mapped[bool | None]


class StudyNote(Base):
    __tablename__ = "study_notes"
    student_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("course_versions.id", ondelete="CASCADE"), primary_key=True)
    body: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
