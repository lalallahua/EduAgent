"""Persist each classroom's teacher preference."""

import sqlalchemy as sa
from alembic import op

revision = "ea200005"
down_revision = "ea200004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("classroom_sessions", sa.Column(
        "teacher_style", sa.String(16), nullable=False, server_default="guided",
    ))


def downgrade():
    op.drop_column("classroom_sessions", "teacher_style")
