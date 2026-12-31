from uuid import UUID

from eduagent_course_dsl import (
    ChapterDocument,
    CourseDocument,
    CourseMetadata,
    Curriculum,
    DiscussionScene,
    InteractiveScene,
    PBLScene,
    QuizScene,
    SlideScene,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.course_service.app.models.course import (
    Chapter,
    Course,
    CourseVersion,
    Scene,
    ScenePayload,
)

SCENE_MODEL_MAP = {
    "slide": SlideScene,
    "quiz": QuizScene,
    "interactive": InteractiveScene,
    "pbl": PBLScene,
    "discussion": DiscussionScene,
}


async def assemble_course_document(
    db: AsyncSession,
    *,
    course_id: UUID,
    version_id: UUID,
    owner_id: UUID,
) -> CourseDocument:
    document, _ = await load_course_snapshot(
        db, course_id=course_id, version_id=version_id, owner_id=owner_id,
    )
    return document


async def load_course_snapshot(
    db: AsyncSession, *, course_id: UUID, version_id: UUID, owner_id: UUID,
) -> tuple[CourseDocument, dict[str, dict]]:
    """Read slide revisions and content together so queued exports keep the same snapshot."""
    stmt = (
        select(Course, CourseVersion)
        .join(
            CourseVersion,
            CourseVersion.course_id == Course.id,
        )
        .where(
            Course.id == course_id,
            Course.owner_id == owner_id,
            CourseVersion.id == version_id,
        )
    )

    result = await db.execute(stmt)
    row = result.one_or_none()

    if row is None:
        raise LookupError(
            "Course version not found"
        )

    course, version = row

    chapter_result = await db.execute(
        select(Chapter)
        .where(
            Chapter.version_id == version_id
        )
        .order_by(Chapter.order_no)
    )

    chapters = list(
        chapter_result.scalars().all()
    )

    scene_result = await db.execute(
        select(Scene, ScenePayload)
        .join(
            ScenePayload,
            ScenePayload.scene_id == Scene.id,
        )
        .where(
            Scene.version_id == version_id
        )
        .order_by(
            Scene.chapter_id,
            Scene.order_no,
        )
    )

    scenes = []
    slide_sources = {}

    for scene, payload in scene_result.all():
        if scene.scene_type == "slide":
            slide_sources[str(scene.id)] = {
                "revision": scene.revision, "content_locale": scene.content_locale,
            }
        model = SCENE_MODEL_MAP[
            scene.scene_type
        ]

        scenes.append(
            model(
                id=scene.id,
                chapter_id=scene.chapter_id,
                order_no=scene.order_no,
                title=scene.title,
                type=scene.scene_type,
                payload=payload.payload_json,
            )
        )

    chapter_order = {chapter.id: chapter.order_no for chapter in chapters}
    scenes.sort(key=lambda scene: (chapter_order[scene.chapter_id], scene.order_no))
    generated = version.generation_metadata

    document = CourseDocument(
        dsl_version=version.dsl_version,
        course_metadata=CourseMetadata(
            course_id=course.id,
            version_id=version.id,
            title=course.title,
            description=course.description,
            version_no=version.version_no,
            state=version.state,
            ppt_mode=generated.get("ppt_mode", "course"),
            ppt_title=generated.get("ppt_title"),
            ppt_theme=generated.get("ppt_theme"),
        ),
        curriculum=Curriculum(
            chapters=[
                ChapterDocument(
                    id=chapter.id,
                    title=chapter.title,
                    order_no=chapter.order_no,
                )
                for chapter in chapters
            ],
            concepts=generated.get("concepts", []),
        ),
        scenes=scenes,
        agent_roster=generated.get("agent_roster", []),
        evidence_manifest=generated.get("evidence_manifest", []),
    )
    return document, slide_sources
