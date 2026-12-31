"""User-controlled learning memory, extraction queue and named conversations."""
from alembic import op

revision="ea200009"
down_revision="ea200008"


def upgrade():
    op.execute("ALTER TABLE knowledge_turns ADD COLUMN title text")
    op.execute("""CREATE TABLE memory_settings (
        actor uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE, enabled boolean NOT NULL DEFAULT true)""")
    op.execute("""CREATE TABLE learning_memories (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), actor uuid NOT NULL REFERENCES users ON DELETE CASCADE,
        course uuid NOT NULL REFERENCES courses ON DELETE CASCADE, scene uuid REFERENCES scenes ON DELETE SET NULL,
        kind text NOT NULL, slot text NOT NULL, topic text NOT NULL, body text NOT NULL,
        origin text NOT NULL, embedding vector, encoder text, updated timestamptz NOT NULL DEFAULT now(),
        UNIQUE(actor,course,kind,slot))""")
    op.execute("""CREATE TABLE memory_inbox (
        trace uuid PRIMARY KEY REFERENCES traces ON DELETE CASCADE, actor uuid REFERENCES users ON DELETE CASCADE,
        course uuid REFERENCES courses ON DELETE CASCADE, scene uuid REFERENCES scenes ON DELETE CASCADE,
        topic text NOT NULL, statement text NOT NULL, queued timestamptz DEFAULT now())""")
    op.execute("""INSERT INTO learning_memories(actor,course,scene,kind,slot,topic,body,origin,updated)
        SELECT m.student_id,m.course_id,(SELECT e.scene_id FROM learning_events e
            WHERE e.student_id=m.student_id AND e.course_id=m.course_id AND e.concept_key=m.concept_key
            ORDER BY e.created_at DESC LIMIT 1),'progress',m.concept_key,m.title,
            COALESCE(m.snapshot->'recent_errors'->0->>'misconception',m.title),'assessment',m.updated_at
        FROM student_concept_mastery m JOIN users u ON u.id=m.student_id""")


def downgrade():
    for name in ("memory_inbox","learning_memories","memory_settings"):
        op.drop_table(name)
    op.drop_column("knowledge_turns","title")
