from uuid import UUID, uuid4

import httpx
from fastapi import (
    APIRouter,
    Depends,
    Header,
    Request,
    Response,
)

from services.api_gateway.app.routes.accounts import authenticated_id

router = APIRouter()

KNOWLEDGE_SERVICE_URL = (
    "http://127.0.0.1:8002"
)


async def proxy(
    request: Request,
    *,
    x_user_id: UUID,
    x_trace_id: UUID | None,
) -> Response:
    trace_id = (
        x_trace_id
        or uuid4()
    )

    target = (
        KNOWLEDGE_SERVICE_URL
        + request.url.path
    )

    if request.url.query:
        target += (
            "?"
            + request.url.query
        )

    headers = {
        "X-User-Id":
            str(x_user_id),
        "X-Trace-Id":
            str(trace_id),
    }

    content_type = (
        request.headers.get(
            "content-type"
        )
    )

    if content_type:
        headers[
            "Content-Type"
        ] = content_type

    body = await request.body()
    if request.url.path.endswith("/knowledge/stream"):
        from fastapi.responses import StreamingResponse
        async def events():
            async with httpx.AsyncClient(timeout=120) as client:
                async with client.stream("POST", target, headers=headers, content=body) as response:
                    response.raise_for_status()
                    async for part in response.aiter_bytes():
                        yield part
        return StreamingResponse(events(), media_type="text/event-stream")

    async with httpx.AsyncClient(
        timeout=120.0
    ) as client:
        response = await client.request(
            request.method,
            target,
            headers=headers,
            content=body,
        )

    return Response(
        content=response.content,
        status_code=(
            response.status_code
        ),
        media_type=(
            response.headers.get(
                "content-type"
            )
        ),
        headers={
            **{name: response.headers[name] for name in ("content-disposition", "cache-control", "x-content-type-options")
               if name in response.headers},
            "X-Trace-Id":
                str(trace_id)
        },
    )


@router.api_route("/knowledge/threads/{thread}",methods=["PATCH","DELETE"])
@router.post("/knowledge/stream")
@router.get("/knowledge/turns")
@router.patch("/knowledge/turns/{key}")
@router.post("/knowledge/answer")
async def knowledge_answer(request: Request, actor: UUID = Depends(authenticated_id)):
    return await proxy(request, x_user_id=actor, x_trace_id=None)


@router.api_route(
    "/materials",
    methods=["GET", "POST"],
)
async def materials_root(
    request: Request,
    x_user_id: UUID = Depends(authenticated_id),
    x_trace_id: UUID | None = Header(
        default=None,
        alias="X-Trace-Id",
    ),
):
    return await proxy(
        request,
        x_user_id=x_user_id,
        x_trace_id=x_trace_id,
    )


@router.api_route(
    "/materials/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE"],
)
async def materials_proxy(
    request: Request,
    path: str,
    x_user_id: UUID = Depends(authenticated_id),
    x_trace_id: UUID | None = Header(
        default=None,
        alias="X-Trace-Id",
    ),
):
    return await proxy(
        request,
        x_user_id=x_user_id,
        x_trace_id=x_trace_id,
    )

@router.get(
    "/knowledge/jobs/{job_id}",
)
async def knowledge_job(
    request: Request,
    job_id: UUID,
    x_user_id: UUID = Depends(authenticated_id),
    x_trace_id: UUID | None = Header(
        default=None,
        alias="X-Trace-Id",
    ),
):
    return await proxy(
        request,
        x_user_id=x_user_id,
        x_trace_id=x_trace_id,
    )

@router.post(
    "/knowledge/search",
)
async def knowledge_search(
    request: Request,
    x_user_id: UUID = Depends(authenticated_id),
    x_trace_id: UUID | None = Header(
        default=None,
        alias="X-Trace-Id",
    ),
):
    return await proxy(
        request,
        x_user_id=x_user_id,
        x_trace_id=x_trace_id,
    )
