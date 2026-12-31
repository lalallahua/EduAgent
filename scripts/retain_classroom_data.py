import asyncio
import logging

from sqlalchemy import text

from services.course_service.app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)


async def purge_expired_history():
    async with AsyncSessionLocal.begin() as db:
        await db.execute(text("DELETE FROM classroom_events WHERE timestamp < NOW() - INTERVAL '1 year'"))
        await db.execute(text("DELETE FROM agent_runs WHERE created_at < NOW() - INTERVAL '1 year'"))
        await db.execute(text("UPDATE agent_runs SET state = state - 'prior_messages' WHERE state ? 'prior_messages'"))
        await db.execute(text("UPDATE agent_checkpoints SET state = state - 'prior_messages' WHERE state ? 'prior_messages'"))
        await db.execute(text("""
            DELETE FROM trajectory_reviews WHERE trace_id IN (
                SELECT id FROM traces WHERE operation = 'classroom.turn'
                AND started_at < NOW() - INTERVAL '1 year'
            )
        """))
        await db.execute(text("""
            WITH RECURSIVE expired(id) AS (
                SELECT id FROM traces WHERE started_at < NOW() - INTERVAL '1 year'
                AND operation IN ('classroom.turn', 'classroom.transcription')
                UNION ALL
                SELECT traces.id FROM traces JOIN expired ON traces.parent_trace_id = expired.id
            ), removed AS (
                DELETE FROM trace_events WHERE trace_id IN (SELECT id FROM expired)
            )
            UPDATE traces SET input_json = NULL, output_json = NULL, error_json = NULL, metadata_json = NULL
            WHERE id IN (SELECT id FROM expired)
            AND (input_json IS NOT NULL OR output_json IS NOT NULL OR error_json IS NOT NULL OR metadata_json IS NOT NULL)
        """))
        await db.execute(text("DELETE FROM account_sessions WHERE expires_at <= NOW()"))


async def main():
    while True:
        try:
            await purge_expired_history()
        except Exception:
            logger.exception("Classroom retention job failed")
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
