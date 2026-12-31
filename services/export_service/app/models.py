from uuid import UUID, uuid4

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from services.course_service.app.db.base import Base, TimestampMixin


class ExportJob(Base, TimestampMixin):
    __tablename__ = "export_jobs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("course_versions.id", ondelete="CASCADE"), index=True,
    )
    owner_id: Mapped[UUID] = mapped_column(index=True)
    trace_id: Mapped[UUID] = mapped_column(ForeignKey("traces.id"))
    format: Mapped[str]
    status: Mapped[str] = mapped_column(default="queued")
    document: Mapped[dict] = mapped_column(JSONB)
    artifact: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None]
