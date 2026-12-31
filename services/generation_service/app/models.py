from uuid import UUID

from sqlalchemy import ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class LearningJob(Base, TimestampMixin):
    __tablename__ = "learning_jobs"
    __table_args__ = (Index("learning_jobs_owner", "owner_id", text("created_at DESC")),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    course_id: Mapped[UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20))
    spec: Mapped[dict] = mapped_column(JSONB)
    outline: Mapped[dict | None] = mapped_column(JSONB)
    done: Mapped[int] = mapped_column(default=0)
    epoch: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)

    def public(self):
        return {"id": self.id, "course_id": self.course_id, "status": self.status, "done": self.done,
                "title": self.outline["title"] if self.outline else self.spec["request"]["topic"],
                "teacher_style": self.spec["teacher_style"], "outline": self.outline, "error": self.error}
