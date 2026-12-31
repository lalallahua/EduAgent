"""Persist slide lectures and classroom playback positions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f327a5dce142"
down_revision = "e5d10c7b624a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("classroom_sessions", sa.Column(
        "player_state", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb"),
    ))
    op.create_index(
        "ix_classroom_sessions_student_version_attempt",
        "classroom_sessions", ["student_id", "course_version_id", "created_at"],
    )
    op.create_table(
        "slide_lectures",
        sa.Column("scene_id", sa.Uuid, sa.ForeignKey("scenes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("locale", sa.String(8), primary_key=True),
        sa.Column("paragraphs", JSONB, nullable=False),
    )


def downgrade():
    op.drop_table("slide_lectures")
    op.drop_index("ix_classroom_sessions_student_version_attempt", table_name="classroom_sessions")
    op.drop_column("classroom_sessions", "player_state")
