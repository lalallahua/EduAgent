from arq import create_pool

from services.course_service.app.tracing.recorder import trace_recorder
from services.export_service.app.models import ExportJob
from services.knowledge_service.app.jobs.queue import get_redis_settings

QUEUE = "arq:exports"


async def enqueue_export(db, document, owner, format, locale, *, parent_trace_id=None, slide_sources=None):
    metadata = document.course_metadata
    trace_id = await trace_recorder.start(
        parent_trace_id=parent_trace_id, trace_type="export", source_service="export-service", operation="course.export",
        actor_type="teacher", actor_id=owner, course_id=metadata.course_id, course_version_id=metadata.version_id,
        input_json={"format": format},
    )
    snapshot = {**document.model_dump(mode="json"), "export_locale": locale}
    if format == "pptx" and slide_sources:
        snapshot["slide_sources"] = slide_sources
    job = ExportJob(version_id=metadata.version_id, owner_id=owner, trace_id=trace_id,
                    format=format, document=snapshot)
    db.add(job)
    await db.commit()
    try:
        pool = await create_pool(get_redis_settings())
        try:
            await pool.enqueue_job("export_course", str(job.id), _job_id=str(job.id), _queue_name=QUEUE)
        finally:
            await pool.aclose()
    except Exception as exc:
        job.status, job.error = "failed", "Unable to enqueue export"
        await db.commit()
        await trace_recorder.failure(trace_id=trace_id, error=exc)
        raise
    return job
