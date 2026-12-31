"""SQL-only tables also belong to the Alembic schema, including retained account data."""
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects.postgresql import JSONB


def register_sql_tables(metadata):
    def fk(name, table, *, primary=False, nullable=False, ondelete="CASCADE"):
        return sa.Column(name, sa.Uuid, sa.ForeignKey(f"{table}.id", ondelete=ondelete),
                         primary_key=primary, nullable=nullable)

    def timestamp(name, *, optional=False):
        return sa.Column(name, sa.DateTime(timezone=True), nullable=optional,
                         server_default=None if optional else sa.func.now())

    sa.Table("account_challenges", metadata, fk("user_id", "users", primary=True),
             sa.Column("purpose", sa.String(16), primary_key=True),
             sa.Column("token", sa.String(64), nullable=False),
             sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    sa.Table("memory_settings", metadata, fk("actor", "users", primary=True),
             sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()))
    sa.Table("learner_preferences", metadata, fk("actor", "users", primary=True),
             sa.Column("settings", JSONB, nullable=False))
    sa.Table("classroom_activity", metadata, fk("session_id", "classroom_sessions", primary=True),
             sa.Column("day", sa.Date, primary_key=True),
             sa.Column("seconds", sa.Integer, nullable=False, server_default="0"), timestamp("last_seen"))
    sa.Table("knowledge_turns", metadata, sa.Column("id", sa.Uuid, primary_key=True),
             sa.Column("thread", sa.Uuid, nullable=False), fk("actor", "users"),
             sa.Column("question", sa.Text, nullable=False), sa.Column("response", JSONB, nullable=False),
             sa.Column("saved", sa.Boolean, nullable=False, server_default=sa.false()),
             timestamp("created_at"), sa.Column("title", sa.Text),
             sa.Index("ix_knowledge_actor_thread", "actor", "thread", "created_at"))
    sa.Table("study_vectors", metadata, fk("actor", "users", primary=True),
             sa.Column("encoder", sa.Text, primary_key=True), sa.Column("fingerprint", sa.Text, primary_key=True),
             sa.Column("embedding", VECTOR, nullable=False), timestamp("created"))
    sa.Table("memory_inbox", metadata, fk("trace", "traces", primary=True),
             fk("actor", "users", nullable=True), fk("course", "courses", nullable=True),
             fk("scene", "scenes", nullable=True), sa.Column("topic", sa.Text, nullable=False),
             sa.Column("statement", sa.Text, nullable=False),
             sa.Column("queued", sa.DateTime(timezone=True), server_default=sa.func.now()),
             sa.Column("attempts", sa.Integer, nullable=False, server_default="0"))
    sa.Table("learning_memories", metadata,
             sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.func.gen_random_uuid()),
             fk("actor", "users"), fk("course", "courses"), fk("scene", "scenes", nullable=True, ondelete="SET NULL"),
             *(sa.Column(key, sa.Text, nullable=False) for key in ("kind", "slot", "topic", "body", "origin")),
             sa.Column("embedding", VECTOR), sa.Column("encoder", sa.Text), timestamp("updated"),
             sa.Column("axis", sa.Text, nullable=False, server_default=""),
             timestamp("retired", optional=True), timestamp("expires", optional=True),
             sa.UniqueConstraint("actor", "course", "kind", "slot"),
             sa.Index("learning_active", "actor", "kind", "axis", postgresql_where=sa.text("retired IS NULL")))
