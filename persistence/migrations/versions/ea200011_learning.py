"""Cache content embeddings and retire stale or superseded teaching memories."""
from alembic import op

revision="ea200011"
down_revision="ea200010"


def upgrade():
    op.execute("""CREATE TABLE study_vectors(
        actor uuid REFERENCES users ON DELETE CASCADE, encoder text, fingerprint text,
        embedding vector NOT NULL, created timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(actor,encoder,fingerprint))""")
    op.execute("""ALTER TABLE learning_memories ADD COLUMN axis text NOT NULL DEFAULT '',
        ADD COLUMN retired timestamptz, ADD COLUMN expires timestamptz""")
    op.execute("""UPDATE learning_memories SET expires=updated+CASE kind
        WHEN 'preference' THEN interval '180 days' WHEN 'goal' THEN interval '90 days'
        WHEN 'episode' THEN interval '30 days' ELSE interval '60 days' END""")
    op.execute("""CREATE INDEX learning_active ON learning_memories(actor,kind,axis)
        WHERE retired IS NULL""")


def downgrade():
    op.execute("DROP TABLE study_vectors")
    op.execute("ALTER TABLE learning_memories DROP COLUMN axis, DROP COLUMN retired, DROP COLUMN expires")
