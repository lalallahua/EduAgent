from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class AgentRun(Base, TimestampMixin):
    __tablename__ = "agent_runs"

    id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"), primary_key=True)
    classroom_id: Mapped[UUID] = mapped_column(
        ForeignKey("classroom_sessions.id", ondelete="CASCADE"), index=True,
    )
    owner_id: Mapped[UUID]
    status: Mapped[str] = mapped_column(String(20), default="pending")
    state: Mapped[dict] = mapped_column(JSONB)
    limits: Mapped[dict] = mapped_column(JSONB)
    usage: Mapped[dict] = mapped_column(JSONB, default=dict)
    steering: Mapped[str | None]
    last_node: Mapped[str | None]
    lease: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_seq: Mapped[int]


class AgentCheckpoint(Base):
    __tablename__ = "agent_checkpoints"

    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True,
    )
    seq: Mapped[int] = mapped_column(primary_key=True)
    node: Mapped[str]
    state: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ToolApproval(Base, TimestampMixin):
    __tablename__ = "tool_approvals"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID]
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"))
    tool: Mapped[str]
    arguments: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    result: Mapped[dict | None] = mapped_column(JSONB)
