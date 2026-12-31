"""Persist runtime checkpoints, learner outcomes, exports and evaluation runs."""

from alembic import op

revision = "c6a34f27e915"
down_revision = "7ab341c526f0"
branch_labels = None
depends_on = None

TIMESTAMPS = "created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()"
TABLES = {
    "agent_runs": f"""
        id uuid PRIMARY KEY REFERENCES traces(id), classroom_id uuid NOT NULL REFERENCES classroom_sessions(id) ON DELETE CASCADE,
        owner_id uuid NOT NULL, status varchar(20) NOT NULL, state jsonb NOT NULL, limits jsonb NOT NULL,
        usage jsonb NOT NULL, steering varchar, last_node varchar, lease uuid, lease_until timestamptz,
        expected_seq integer NOT NULL, {TIMESTAMPS}
    """,
    "agent_checkpoints": """
        run_id uuid NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE, seq integer NOT NULL, node varchar NOT NULL,
        state jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (run_id, seq)
    """,
    "tool_approvals": f"""
        id uuid PRIMARY KEY, owner_id uuid NOT NULL, course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
        trace_id uuid NOT NULL REFERENCES traces(id), tool varchar NOT NULL, arguments jsonb NOT NULL,
        status varchar(20) NOT NULL, result jsonb, {TIMESTAMPS}
    """,
    "student_concept_mastery": f"""
        student_id uuid NOT NULL, course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE, concept_key varchar NOT NULL,
        title varchar NOT NULL, snapshot jsonb NOT NULL, PRIMARY KEY (student_id, course_id, concept_key), {TIMESTAMPS}
    """,
    "learning_events": f"""
        id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES classroom_sessions(id) ON DELETE CASCADE,
        course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE, scene_id uuid NOT NULL REFERENCES scenes(id) ON DELETE CASCADE,
        student_id uuid NOT NULL, trace_id uuid NOT NULL UNIQUE REFERENCES traces(id), concept_key varchar NOT NULL,
        kind varchar NOT NULL, score double precision NOT NULL, detail jsonb NOT NULL, {TIMESTAMPS}
    """,
    "project_submissions": f"""
        session_id uuid NOT NULL REFERENCES classroom_sessions(id) ON DELETE CASCADE,
        scene_id uuid NOT NULL REFERENCES scenes(id) ON DELETE CASCADE, task_id varchar NOT NULL, revision integer NOT NULL,
        content varchar NOT NULL, assessment jsonb NOT NULL, trace_id uuid NOT NULL REFERENCES traces(id),
        PRIMARY KEY (session_id, scene_id, task_id), {TIMESTAMPS}
    """,
    "export_jobs": f"""
        id uuid PRIMARY KEY, version_id uuid NOT NULL REFERENCES course_versions(id) ON DELETE CASCADE,
        owner_id uuid NOT NULL, trace_id uuid NOT NULL REFERENCES traces(id), format varchar NOT NULL,
        status varchar NOT NULL, document jsonb NOT NULL, artifact jsonb, error varchar, {TIMESTAMPS}
    """,
    "trajectory_reviews": f"""
        trace_id uuid PRIMARY KEY REFERENCES traces(id), teacher_id uuid NOT NULL,
        accepted boolean NOT NULL, correction jsonb, {TIMESTAMPS}
    """,
    "eval_runs": f"""
        id uuid PRIMARY KEY, course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
        owner_id uuid NOT NULL, report jsonb NOT NULL, {TIMESTAMPS}
    """,
    "policy_rollouts": f"""
        course_id uuid PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE,
        eval_id uuid NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE, profile varchar NOT NULL,
        percentage integer NOT NULL, {TIMESTAMPS}
    """,
}

INDEXES = {
    "agent_runs": ["classroom_id"], "tool_approvals": ["course_id"],
    "learning_events": ["course_id", "session_id"], "export_jobs": ["owner_id", "version_id"],
    "eval_runs": ["course_id"],
}


def upgrade():
    for table, columns in TABLES.items():
        op.execute(f"CREATE TABLE {table} ({columns})")
        for column in INDEXES.get(table, []):
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table in reversed(TABLES):
        op.drop_table(table)
