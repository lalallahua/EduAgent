"""Bound asynchronous extraction attempts."""
from alembic import op
revision="ea200010"
down_revision="ea200009"


def upgrade():
    op.execute("ALTER TABLE memory_inbox ADD COLUMN attempts int NOT NULL DEFAULT 0")


def downgrade():
    op.drop_column("memory_inbox","attempts")
