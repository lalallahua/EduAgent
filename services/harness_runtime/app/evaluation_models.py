from uuid import UUID, uuid4

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class TrajectoryReview(Base, TimestampMixin):
    __tablename__ = "trajectory_reviews"

    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"), primary_key=True)
    teacher_id: Mapped[UUID]
    accepted: Mapped[bool]
    correction: Mapped[dict | None] = mapped_column(JSONB)


class EvalRun(Base, TimestampMixin):
    __tablename__ = "eval_runs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[UUID]
    report: Mapped[dict] = mapped_column(JSONB)


class Rollout(Base, TimestampMixin):
    __tablename__ = "policy_rollouts"

    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    eval_id: Mapped[UUID] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"))
    candidate: Mapped[str | None]
    profile: Mapped[str]
    percentage: Mapped[int]
