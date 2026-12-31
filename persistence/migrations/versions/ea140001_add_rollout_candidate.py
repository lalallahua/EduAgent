"""Allow an evaluated classroom policy to select a configured candidate deployment."""
from alembic import op
import sqlalchemy as sa

revision = "ea140001"
down_revision = "b841f56da920"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("policy_rollouts", sa.Column("candidate", sa.String(), nullable=True))


def downgrade():
    op.drop_column("policy_rollouts", "candidate")
