from logging import getLogger
from subprocess import SubprocessError
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Response
from minio.error import S3Error
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import CourseVersion
from services.course_service.app.services.course_document import load_course_snapshot
from services.export_service.app.jobs import enqueue_export
from services.export_service.app.models import ExportJob
from services.export_service.app.ppt.document import LEGACY_SKILLS, SKILLS
from services.export_service.app.ppt.preview import load_preview, preview_prefix
from services.generation_service.app.skill_prompts import ppt_skill
from services.knowledge_service.app.services.storage import object_storage

app = FastAPI(title="EduAgent Export Service")
router = APIRouter()
logger = getLogger(__name__)


class ExportRequest(BaseModel):
    course_id: UUID
    version_id: UUID
    format: Literal["pptx", "html", "zip", "mp4"]
    locale: Literal["zh-CN", "en"] = "zh-CN"


def detail(job):
    artifact = job.artifact or {}
    variants = artifact.get("variants", {})
    failures = artifact.get("failed_variants", {})
    result = {"id": job.id, "course_version_id": job.version_id, "status": job.status,
              "trace_id": job.trace_id, "format": job.format, "error": job.error, "size": artifact.get("bytes")}
    if job.format == "pptx" and (variants or job.status != "success"):
        expected = ppt_skill(job.document.get("course_metadata", {}).get("ppt_mode", "course"))
        skills = ({expected: SKILLS[expected]} if job.status in {"queued", "processing"} or not variants
                  else {key: name for key, name in (SKILLS | LEGACY_SKILLS).items() if key in variants or key in failures})
        result["variants"] = [{
            "id": key, "name": name, "size": variants.get(key, {}).get("bytes"),
            "status": "success" if key in variants else "failed" if key in failures or job.status == "failed" else "queued",
            "error": failures.get(key), "filename": f"course-{key}.pptx",
            "html_filename": variants.get(key, {}).get("html", {}).get("filename"),
        } for key, name in skills.items()]
    return result


async def find(db, export_id, owner):
    job = await db.get(ExportJob, export_id)
    if job is None or job.owner_id != owner:
        raise HTTPException(404, "Export not found")
    return job


@router.post("/exports", status_code=202)
async def schedule(request: ExportRequest, owner: UUID = Depends(current_user_id),
                   db: AsyncSession = Depends(get_db)):
    try:
        doc, slide_sources = await load_course_snapshot(
            db, course_id=request.course_id, version_id=request.version_id, owner_id=owner,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not doc.scenes:
        raise HTTPException(422, "Add a scene before exporting")
    job = await enqueue_export(db, doc, owner, request.format, request.locale, slide_sources=slide_sources)
    return detail(job)


@router.get("/courses/{course_id}/versions/{version_id}/exports/pptx")
async def latest_ppt_export(course_id: UUID, version_id: UUID, owner: UUID = Depends(current_user_id),
                            db: AsyncSession = Depends(get_db)):
    job = await db.scalar(
        select(ExportJob).join(CourseVersion, CourseVersion.id == ExportJob.version_id)
        .where(CourseVersion.course_id == course_id, ExportJob.version_id == version_id,
               ExportJob.owner_id == owner, ExportJob.format == "pptx")
        .order_by(ExportJob.created_at.desc(), ExportJob.id.desc()).limit(1)
    )
    return detail(job) if job else None


@router.get("/exports/{export_id}")
async def status(export_id: UUID, owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    return detail(await find(db, export_id, owner))


def ppt_artifact(job, skill):
    if job.format != "pptx" or skill not in SKILLS | LEGACY_SKILLS:
        raise HTTPException(404, "PPT skill not found")
    result = (job.artifact or {}).get("variants", {}).get(skill)
    if result is None:
        raise HTTPException(409, "Export is not ready")
    return result


@router.get("/exports/{export_id}/preview")
async def preview_ppt(export_id: UUID, skill: str, owner: UUID = Depends(current_user_id),
                      db: AsyncSession = Depends(get_db)):
    job = await find(db, export_id, owner)
    artifact = ppt_artifact(job, skill)
    await db.commit()
    try:
        return await load_preview(job, skill, artifact)
    except (OSError, SubprocessError, ValueError) as error:
        logger.exception("Could not render PPT preview for %s (%s)", export_id, skill)
        raise HTTPException(502, "Could not render the PPT preview.") from error


@router.get("/exports/{export_id}/preview/{page}")
async def preview_ppt_page(export_id: UUID, skill: str, page: int = Path(ge=1),
                           owner: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    job = await find(db, export_id, owner)
    ppt_artifact(job, skill)
    try:
        data = await object_storage.get_bytes(key=f"{preview_prefix(job.id, skill)}/{page}.png")
    except S3Error as error:
        if error.code == "NoSuchKey":
            raise HTTPException(404, "PPT preview page not found") from error
        raise
    return Response(data, media_type="image/png")


@router.get("/exports/{export_id}/file")
async def download(export_id: UUID, skill: str | None = None, media: Literal["pptx", "html"] = "pptx",
                   owner: UUID = Depends(current_user_id),
                   db: AsyncSession = Depends(get_db)):
    job = await find(db, export_id, owner)
    if skill:
        artifact = ppt_artifact(job, skill)
        if media == "html":
            artifact = artifact.get("html")
    else:
        artifact = job.artifact if job.status in {"success", "partial"} else None
    if artifact is None:
        raise HTTPException(409, "Export is not ready")
    filename = artifact.get("filename", f"course.{job.format}")
    data = await object_storage.get_bytes(key=artifact["key"])
    return Response(data, media_type=artifact["content_type"], headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
    })


app.include_router(router)
