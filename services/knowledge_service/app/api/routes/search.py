from uuid import UUID
from sqlalchemy import text
from services.course_service.app.db.session import AsyncSessionLocal

from fastapi import (
    APIRouter,
    Depends,
    Header,
)

from services.course_service.app.tracing.recorder import (
    trace_recorder,
)
from services.knowledge_service.app.schemas.material import (
    SearchRequest,
    SearchResult,
)
from services.knowledge_service.app.services.answers import AnswerRequest, answer_question, stream_answer
from services.knowledge_service.app.services.search_service import (
    search_course,
)

router = APIRouter()


def current_user_id(
    x_user_id: UUID = Header(
        alias="X-User-Id"
    ),
) -> UUID:
    return x_user_id


def incoming_trace_id(
    x_trace_id: UUID | None = Header(
        default=None,
        alias="X-Trace-Id",
    ),
) -> UUID | None:
    return x_trace_id


@router.post("/knowledge/answer")
async def answer(payload: AnswerRequest, actor: UUID = Depends(current_user_id)):
    return await answer_question(payload, actor)


@router.post(
    "/knowledge/search",
    response_model=list[SearchResult],
)
async def search(
    payload: SearchRequest,
    owner_id: UUID = Depends(
        current_user_id
    ),
    trace_id: UUID | None = Depends(
        incoming_trace_id
    ),
):
    trace_id = await trace_recorder.start(
        trace_id=trace_id,
        trace_type="knowledge_retrieval",
        source_service="knowledge-service",
        operation="knowledge.search",
        actor_type="teacher",
        actor_id=owner_id,
        course_id=payload.course_id,
        input_json={
            "query": payload.query,
            "top_k": payload.top_k,
        },
    )

    try:
        results = await search_course(
            course_id=payload.course_id,
            owner_id=owner_id,
            query=payload.query,
            top_k=payload.top_k,
        )

        await trace_recorder.event(
            trace_id=trace_id,
            seq=1,
            event_type="retrieval.result",
            node="pgvector",
            payload_json={
                "result_count":
                    len(results),
                "evidence_ids": [
                    str(
                        result[
                            "evidence_id"
                        ]
                    )
                    for result
                    in results
                ],
            },
        )

        await trace_recorder.success(
            trace_id=trace_id,
            output_json={
                "result_count":
                    len(results)
            },
        )

        return results

    except Exception as exc:
        await trace_recorder.failure(
            trace_id=trace_id,
            error=exc,
        )

        raise


@router.get("/knowledge/turns")
async def turns(actor: UUID = Depends(current_user_id)):
    async with AsyncSessionLocal() as db:
        result = await db.execute(text("""SELECT id, thread, title, question, response, saved, created_at
            FROM knowledge_turns WHERE actor=:actor ORDER BY created_at DESC"""), {"actor": actor})
        return [{"id": row.id, "thread": row.thread, "title":row.title, "question": row.question, **row.response,
                 "created_at": row.created_at, "saved": row.saved} for row in result]


@router.patch("/knowledge/turns/{key}")
async def save_turn(key: UUID, saved: bool, actor: UUID = Depends(current_user_id)):
    async with AsyncSessionLocal() as db:
        result = await db.scalar(text("""UPDATE knowledge_turns SET saved=:saved
            WHERE id=:key AND actor=:actor RETURNING saved"""), {"actor": actor, "key": key, "saved": saved})
        await db.commit()
        return {"saved": result}

from pydantic import BaseModel
from services.course_service.app.services.workflow_stream import event_stream


class Rename(BaseModel):
    title: str


@router.patch("/knowledge/threads/{thread}")
async def rename(thread: UUID, payload: Rename, actor: UUID = Depends(current_user_id)):
    async with AsyncSessionLocal.begin() as db:
        await db.execute(text("UPDATE knowledge_turns SET title=:title WHERE thread=:thread AND actor=:actor"),
                         {"actor":actor,"thread":thread,"title":payload.title})
    return {"title":payload.title}


@router.delete("/knowledge/threads/{thread}")
async def remove(thread: UUID, actor: UUID = Depends(current_user_id)):
    async with AsyncSessionLocal.begin() as db:
        await db.execute(text("DELETE FROM knowledge_turns WHERE thread=:thread AND actor=:actor"),
                         {"actor":actor,"thread":thread})
    return {"deleted":True}

@router.post("/knowledge/stream")
async def stream(payload: AnswerRequest, actor: UUID = Depends(current_user_id)):
    return event_stream(stream_answer(payload, actor))
