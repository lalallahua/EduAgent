"""Semantic learning records and independent review attempts."""
from alembic import op

revision = "ea200007"
down_revision = "ea200006"


def upgrade():
    op.execute("ALTER TABLE student_concept_mastery ADD COLUMN embedding vector, ADD COLUMN encoder text")
    op.execute("""
        CREATE TABLE review_cards (
            id uuid PRIMARY KEY,
            event_id uuid NOT NULL REFERENCES learning_events ON DELETE CASCADE,
            content jsonb NOT NULL, choice integer, correct boolean,
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX review_cards_event ON review_cards(event_id)")
    op.execute("""
        CREATE TABLE study_notes (
            student_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            scene_id uuid NOT NULL REFERENCES scenes ON DELETE CASCADE,
            body text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY(student_id, scene_id)
        )
    """)


def downgrade():
    op.drop_table("study_notes")
    op.drop_table("review_cards")
    op.execute("ALTER TABLE student_concept_mastery DROP COLUMN embedding, DROP COLUMN encoder")
