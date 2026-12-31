"""Profile avatar and automatic self-study generation."""
from alembic import op

revision = "ea200012"
down_revision = "ea200011"


def upgrade():
    op.execute("ALTER TABLE users ADD COLUMN avatar_key text")
    op.execute("""UPDATE learner_preferences SET settings=settings -
        ARRAY['teacher','interactive','review','web','level','goal','duration']::text[]""")
    # Pending approvals remain paused until the learner chooses to resume.
    op.execute("""UPDATE learning_jobs SET status='cancelled',epoch=epoch+1
        WHERE status IN ('sample','review')""")
    op.execute("""UPDATE learning_jobs SET spec=spec - 'review' - 'preview' - 'sample'
        WHERE spec ?| ARRAY['review','preview','sample']""")


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN avatar_key")
