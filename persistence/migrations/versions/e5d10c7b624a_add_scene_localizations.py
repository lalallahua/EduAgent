"""Store scene language and translated snapshots by revision."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e5d10c7b624a"
down_revision = "c6a34f27e915"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scenes", sa.Column("content_locale", sa.String(8), nullable=True))
    op.create_table(
        "scene_localizations",
        sa.Column("scene_id", sa.Uuid, sa.ForeignKey("scenes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("locale", sa.String(8), primary_key=True),
        sa.Column("snapshot", JSONB, nullable=False),
    )


def downgrade():
    op.drop_table("scene_localizations")
    op.drop_column("scenes", "content_locale")
