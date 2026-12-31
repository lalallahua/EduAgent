from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class ClassroomSession(Base, TimestampMixin):
    __tablename__ = "classroom_sessions"
    __table_args__ = (Index("ix_classroom_sessions_student_version_attempt", "student_id",
                            "course_version_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    course_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("course_versions.id", ondelete="CASCADE"), index=True,
    )
    student_id: Mapped[UUID]
    scene_index: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    state: Mapped[dict] = mapped_column(JSONB, default=dict)
    teacher_style: Mapped[str] = mapped_column(String(16), server_default="guided", default="guided")
    player_state: Mapped[dict] = mapped_column(JSONB, default=dict)
    next_seq: Mapped[int] = mapped_column(Integer, default=1)


class SlideLecture(Base):
    __tablename__ = "slide_lectures"

    scene_id: Mapped[UUID] = mapped_column(ForeignKey("scenes.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    locale: Mapped[str] = mapped_column(String(8), primary_key=True)
    paragraphs: Mapped[list[str]] = mapped_column(JSONB)
    detailed: Mapped[bool] = mapped_column(default=False)


class ClassroomEvent(Base):
    __tablename__ = "classroom_events"

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), primary_key=True,
    )
    seq: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSONB)
    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"))
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())
