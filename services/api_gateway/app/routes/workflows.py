from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from services.api_gateway.app.routes.accounts import authenticated_id

router = APIRouter()


def proxy_to(port: int):
    async def proxy(request: Request, user_id: UUID = Depends(authenticated_id)):
        headers = {"X-User-Id": str(user_id)}
        for name in ("content-type", "x-trace-id", "last-event-id", "range"):
            if name in request.headers:
                headers[name] = request.headers[name]
        client = httpx.AsyncClient(timeout=240)
        try:
            upstream = await client.send(
                client.build_request(
                    request.method,
                    f"http://127.0.0.1:{port}{request.url.path}",
                    params=request.query_params,
                    headers=headers,
                    content=await request.body(),
                ),
                stream=True,
            )
        except httpx.RequestError as exc:
            await client.aclose()
            raise HTTPException(502, "Workflow service unavailable") from exc

        async def close():
            await upstream.aclose()
            await client.aclose()

        content_type = upstream.headers.get("content-type")
        if content_type and content_type.startswith("text/event-stream"):
            return StreamingResponse(
                upstream.aiter_bytes(), status_code=upstream.status_code,
                media_type=content_type, headers={"Cache-Control": "no-cache, no-transform"},
                background=BackgroundTask(close),
            )
        try:
            return Response(
                await upstream.aread(), upstream.status_code, media_type=content_type,
                headers={
                    name: upstream.headers[name]
                    for name in ("content-disposition", "content-range", "accept-ranges", "cache-control")
                    if name in upstream.headers
                },
            )
        finally:
            await close()

    return proxy


for port, routes in (
    (8001, [
        ("/courses/{course_id}/versions/{version_id}/document", ["GET"]),
        ("/courses/{course_id}/versions/{version_id}/publish", ["POST"]),
        ("/courses/{course_id}/versions/{version_id}/chapters", ["GET", "POST"]),
        ("/chapters/{chapter_id}/scenes", ["GET", "POST"]),
        ("/scenes/{scene_id}", ["GET", "PATCH"]),
        ("/scenes/{scene_id}/revisions", ["GET"]),
        ("/scenes/{scene_id}/revisions/{proposal_id}/approve", ["POST"]),
    ]),
    (8003, [
        ("/catalog/{course_id}/copy", ["POST"]),
        ("/generation/ppt-theme", ["POST"]),
        ("/generation/ppt-layouts", ["POST"]),
        ("/courses/{course_id}/versions/{version_id}/ppt-import", ["POST"]),
        ("/scenes/{scene_id}", ["DELETE"]),
        ("/scenes/{scene_id}/duplicate", ["POST"]),
        ("/scenes/{scene_id}/position", ["POST"]),
        ("/scenes/{scene_id}/fact-check", ["POST"]),
        ("/scenes/{scene_id}/narration", ["POST"]),
        ("/learning-courses/level", ["POST"]),
        ("/learning-courses/generate", ["POST"]),
        ("/learning-courses/tasks", ["GET"]),
        ("/learning-courses/progress", ["GET"]),
        ("/learning-courses/tasks/{task_id}/{action}", ["POST"]),
        ("/courses/{course_id}/generation/outline", ["POST"]),
        ("/courses/{course_id}/generation/draft", ["POST"]),
        ("/scenes/{scene_id}/proposals", ["POST"]),
        ("/scenes/{scene_id}/localized", ["GET"]),
        ("/courses/{course_id}/versions/{version_id}/author", ["POST"]),
        ("/courses/{course_id}/versions/{version_id}/draft-copy", ["POST"]),
    ]),
    (8004, [
        ("/study/preferences", ["GET", "PUT"]),
        ("/study/activity/{session_id}", ["POST"]),
        ("/study/history", ["GET"]),
        ("/study/materials", ["GET"]),
        ("/study/metrics", ["GET"]),
        ("/study/paths", ["GET"]),
        ("/study/map", ["GET"]),
        ("/study/report", ["GET"]),
        ("/study/errors/{event_id}/practice", ["POST"]),
        ("/study/practice/{card_id}", ["POST"]),
        ("/classrooms/{session_id}/note", ["GET", "POST"]),
        ("/classrooms/{session_id}/summary", ["GET"]),
        ("/classrooms/courses", ["GET"]),
        ("/classrooms/courses/{version_id}/resume", ["GET"]),
        ("/classrooms", ["POST"]),
        ("/classrooms/{session_id}", ["GET"]),
        ("/classrooms/{session_id}/messages", ["POST"]),
        ("/classrooms/{session_id}/scene", ["GET"]),
        ("/classrooms/{session_id}/navigation", ["POST"]),
        ("/classrooms/{session_id}/player", ["PATCH"]),
        ("/classrooms/{session_id}/data-consent", ["PATCH"]),
        ("/classrooms/{session_id}/lectures/{scene_id}", ["GET"]),
        ("/classrooms/{session_id}/lectures/{scene_id}/prepare", ["POST"]),
        ("/classrooms/{session_id}/lectures/{scene_id}/audio/{paragraph}", ["GET"]),
        ("/classrooms/{session_id}/sources/{evidence_id}", ["GET"]),
        ("/classrooms/{session_id}/events", ["GET"]),
        ("/classrooms/{session_id}/runs", ["GET"]),
        ("/classrooms/{session_id}/runs/{run_id}/control", ["POST"]),
        ("/classrooms/{session_id}/runs/{run_id}/resume", ["POST"]),
        ("/classrooms/{session_id}/mastery", ["GET"]),
        ("/classrooms/{session_id}/quizzes/{scene_id}", ["GET", "POST"]),
        ("/classrooms/{session_id}/projects/{scene_id}", ["GET"]),
        ("/classrooms/{session_id}/projects/{scene_id}/workspace", ["GET", "PATCH", "POST"]),
        ("/classrooms/{session_id}/projects/{scene_id}/rgb", ["GET", "POST", "PATCH"]),
        ("/classrooms/{session_id}/projects/{scene_id}/tasks/{task_id}", ["POST"]),
        ("/courses/{course_id}/tools", ["GET", "POST"]),
        ("/courses/{course_id}/tool-approvals/{approval_id}", ["POST"]),
        ("/courses/{course_id}/traces", ["GET"]),
        ("/courses/{course_id}/traces/{trace_id}", ["GET"]),
        ("/courses/{course_id}/traces/{trace_id}/review", ["POST"]),
        ("/courses/{course_id}/evals", ["GET", "POST"]),
        ("/courses/{course_id}/evals/{eval_id}/rating", ["POST"]),
        ("/courses/{course_id}/feedback", ["GET"]),
        ("/courses/{course_id}/datasets/{variant}", ["GET"]),
        ("/courses/{course_id}/rollout", ["POST"]),
        ("/ops/overview", ["GET"]),
        ("/classrooms/{session_id}/speech/{seq}", ["GET"]),
        ("/classrooms/{session_id}/transcription", ["POST"]),
        ("/courses/{course_id}/versions/{version_id}/exports/pptx", ["GET"]),
        ("/exports", ["POST"]),
        ("/exports/{export_id}", ["GET"]),
        ("/exports/{export_id}/file", ["GET"]),
        ("/exports/{export_id}/preview", ["GET"]),
        ("/exports/{export_id}/preview/{page}", ["GET"]),
    ]),
):
    endpoint = proxy_to(port)
    for path, methods in routes:
        for method in methods:
            router.add_api_route(path, endpoint, methods=[method], name=f"{method} {path}")
