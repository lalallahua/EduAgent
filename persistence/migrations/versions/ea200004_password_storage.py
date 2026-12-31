"""Store the full salt and derived password representation."""
import sqlalchemy as sa
from alembic import op

revision = "ea200004"
down_revision = "ea200003"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("account_credentials", "password", existing_type=sa.String(160), type_=sa.Text())


def downgrade():
    op.alter_column("account_credentials", "password", existing_type=sa.Text(), type_=sa.String(256))
