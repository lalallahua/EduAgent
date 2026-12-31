"""Learner preferences, time spent in class and personal knowledge conversations."""
from alembic import op

revision = "ea200008"
down_revision = "ea200007"


def upgrade():
    op.execute("""CREATE TABLE learner_preferences (
        actor uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        settings jsonb NOT NULL)""")
    op.execute("""CREATE TABLE classroom_activity (
        session_id uuid REFERENCES classroom_sessions(id) ON DELETE CASCADE,
        day date NOT NULL, seconds integer NOT NULL DEFAULT 0,
        last_seen timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(session_id, day))""")
    op.execute("""CREATE TABLE knowledge_turns (
        id uuid PRIMARY KEY, thread uuid NOT NULL,
        actor uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        question text NOT NULL, response jsonb NOT NULL, saved boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_knowledge_actor_thread ON knowledge_turns(actor, thread, created_at)")


def downgrade():
    op.drop_table("knowledge_turns")
    op.drop_table("classroom_activity")
    op.drop_table("learner_preferences")
