"""Public and account-scoped material sharing."""
import sqlalchemy as sa
from alembic import op

revision = "ea200002"
down_revision = "ea200001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("materials", sa.Column("publicly_shared", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "material_grants",
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_material_grants_user_id", "material_grants", ["user_id"])


def downgrade():
    op.drop_table("material_grants")
    op.drop_column("materials", "publicly_shared")
