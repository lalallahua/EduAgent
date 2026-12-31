"""Allow new content to use its existing database and storage identifiers."""
import sqlalchemy as sa
from alembic import op

revision = "ea200003"
down_revision = "ea200002"
branch_labels = None
depends_on = None

COLUMNS = (("assets", "checksum_sha256"), ("material_chunks", "checksum_sha256"),
           ("evidence_refs", "quote_hash"))


def upgrade():
    for table, column in COLUMNS:
        op.alter_column(table, column, existing_type=sa.String(64), nullable=True)


def downgrade():
    for table, column in COLUMNS:
        op.execute(sa.text(f"UPDATE {table} SET {column} = '' WHERE {column} IS NULL"))
        op.alter_column(table, column, existing_type=sa.String(64), nullable=False)
