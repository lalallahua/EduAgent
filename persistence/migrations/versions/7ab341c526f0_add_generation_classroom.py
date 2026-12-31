"""Persist generated course metadata and classroom turns."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "7ab341c526f0"
down_revision = "54e573ed70aa"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("course_versions", sa.Column(
        "generation_metadata", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"),
    ))
    op.create_table(
        "classroom_sessions",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("course_version_id", sa.Uuid, sa.ForeignKey("course_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Uuid, nullable=False),
        sa.Column("scene_index", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("next_seq", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_classroom_sessions_course_version_id", "classroom_sessions", ["course_version_id"])
    op.create_table(
        "classroom_events",
        sa.Column("session_id", sa.Uuid, sa.ForeignKey("classroom_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seq", sa.Integer, primary_key=True),
        sa.Column("type", sa.String(40), nullable=False),
        sa.Column("actor", sa.String(20), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("trace_id", sa.Uuid, sa.ForeignKey("traces.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("classroom_events")
    op.drop_table("classroom_sessions")
    op.drop_column("course_versions", "generation_metadata")
