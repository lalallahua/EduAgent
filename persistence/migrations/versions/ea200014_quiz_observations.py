"""Keep one observation per student-model trace event, including multi-question quizzes."""
import sqlalchemy as sa
from alembic import op

revision = "ea200014"
down_revision = "ea200013"


def upgrade():
    op.add_column("learning_events", sa.Column("trace_seq", sa.Integer(), nullable=False, server_default="100"))
    op.create_unique_constraint("uq_learning_trace_step", "learning_events", ["trace_id", "trace_seq"])
    op.drop_constraint("learning_events_trace_id_key", "learning_events", type_="unique")


def downgrade():
    # Restore uniqueness first. PostgreSQL rejects a lossy downgrade after multi-question submissions.
    op.create_unique_constraint("learning_events_trace_id_key", "learning_events", ["trace_id"])
    op.drop_constraint("uq_learning_trace_step", "learning_events", type_="unique")
    op.drop_column("learning_events", "trace_seq")
