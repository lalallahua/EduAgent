"""Durable personal course checkpoints."""
from alembic import op

revision = "ea200006"
down_revision = "ea200005"


def upgrade():
    op.execute("""
        CREATE TABLE learning_jobs (
            id uuid PRIMARY KEY,
            course_id uuid NOT NULL REFERENCES courses ON DELETE CASCADE,
            owner_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            status varchar(20) NOT NULL, spec jsonb NOT NULL,
            outline jsonb, done integer NOT NULL DEFAULT 0, epoch integer NOT NULL DEFAULT 0,
            error text, created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX learning_jobs_owner ON learning_jobs(owner_id, created_at DESC)")


def downgrade():
    op.drop_table("learning_jobs")
