from sqlalchemy import func, or_, select

from services.course_service.app.models.course import Course, CourseVersion


def audience(actor=None):
    published = CourseVersion.generation_metadata["personal"].as_boolean().is_not(True)
    return published if actor is None else or_(published, Course.owner_id == actor)


def newest_published(actor=None):
    return (
        select(
            CourseVersion.course_id, CourseVersion.id.label("version_id"), CourseVersion.version_no,
            func.row_number().over(
                partition_by=CourseVersion.course_id, order_by=CourseVersion.version_no.desc(),
            ).label("rank"),
        ).join(Course, Course.id == CourseVersion.course_id)
        .where(CourseVersion.state == "published", audience(actor)).subquery()
    )


async def browse_courses(db, query="", actor=None, offset=0, limit=24):
    latest = newest_published(actor)
    statement = select(Course.id, Course.title, Course.description, latest.c.version_id, latest.c.version_no,
                       audience()).join(
        latest, (latest.c.course_id == Course.id) & (latest.c.rank == 1),
    ).join(CourseVersion, CourseVersion.id == latest.c.version_id)
    if query:
        statement = statement.where(or_(Course.title.icontains(query, autoescape=True),
                                        Course.description.icontains(query, autoescape=True)))
    rows = await db.execute(statement.order_by(Course.updated_at.desc(), Course.id).offset(offset).limit(limit))
    return [{"course_id": id, "title": title, "description": description, "version_id": version,
             "version_no": number, "is_public": public}
            for id, title, description, version, number, public in rows]
