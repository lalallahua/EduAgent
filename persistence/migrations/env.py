import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from services.course_service.app.core.config import settings
from services.course_service.app.db.base import Base

# Important:
# Import ORM models so that they are registered in Base.metadata
import services.course_service.app.models
import services.course_service.app.models.account
import services.knowledge_service.app.models
import services.agent_service.app.models
import services.export_service.app.models
import services.harness_runtime.app.evaluation_models
import services.harness_runtime.app.models
import services.generation_service.app.models
import services.learner_service.app.models  # noqa: F401
from persistence.migrations.sql_tables import register_sql_tables

config = context.config


# Do not store database secrets in alembic.ini.
# Use DATABASE_URL loaded from the project's .env instead.
config.set_main_option(
    "sqlalchemy.url",
    settings.database_url.replace("%", "%%"),
)


if config.config_file_name is not None:
    fileConfig(config.config_file_name)


target_metadata = Base.metadata
register_sql_tables(target_metadata)


def run_migrations_offline() -> None:
    """Run migrations without opening a DB connection."""

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(
            config.config_ini_section,
            {}
        ),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
