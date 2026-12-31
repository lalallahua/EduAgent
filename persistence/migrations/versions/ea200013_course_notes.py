"""One learner notebook for each course version, in teaching order."""
from alembic import op

revision = "ea200013"
down_revision = "ea200012"


def upgrade():
    op.execute("LOCK TABLE study_notes IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        CREATE TABLE course_notes (
            student_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
            version_id uuid NOT NULL REFERENCES course_versions ON DELETE CASCADE,
            body text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (student_id, version_id)
        )
    """)
    op.execute(r"""
        INSERT INTO course_notes (student_id, version_id, body, updated_at)
        SELECT n.student_id, s.version_id,
               string_agg(n.body, E'\n\n' ORDER BY c.order_no, s.order_no), max(n.updated_at)
        FROM study_notes n JOIN scenes s ON s.id = n.scene_id JOIN chapters c ON c.id = s.chapter_id
        GROUP BY n.student_id, s.version_id
    """)
    op.drop_table("study_notes")
    op.rename_table("course_notes", "study_notes")


def downgrade():
    # An edited course notebook can only be restored as a single note on the first scene.
    op.execute("ALTER TABLE study_notes ADD COLUMN scene_id uuid REFERENCES scenes ON DELETE CASCADE")
    op.execute("""
        UPDATE study_notes n SET scene_id = (
            SELECT s.id FROM scenes s JOIN chapters c ON c.id=s.chapter_id
            WHERE s.version_id=n.version_id ORDER BY c.order_no, s.order_no LIMIT 1
        )
    """)
    op.drop_column("study_notes", "version_id")
    op.create_primary_key("study_notes_pkey", "study_notes", ["student_id", "scene_id"])
