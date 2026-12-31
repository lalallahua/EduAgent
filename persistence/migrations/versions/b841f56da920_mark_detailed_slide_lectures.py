"""Identify expanded slide lectures and their matching audio."""

import sqlalchemy as sa
from alembic import op

revision = "b841f56da920"
down_revision = "f327a5dce142"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("slide_lectures", sa.Column(
        "detailed", sa.Boolean(), nullable=False, server_default=sa.false(),
    ))


def downgrade():
    op.drop_column("slide_lectures", "detailed")
