import os
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from services.api_gateway.app.routes.accounts import authenticated_id
from services.api_gateway.app.routes.accounts import router as accounts_router
from services.api_gateway.app.routes.knowledge import (
    router as knowledge_router,
)
from services.api_gateway.app.routes.workflows import router as workflows_router
from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.services.public_catalog import browse_courses

COURSE_SERVICE_URL = os.getenv(
    "COURSE_SERVICE_URL",
    "http://127.0.0.1:8001",
)


app = FastAPI(
    title="EduAgent API",
    version="0.1.0",
    description="Backend API Gateway for EduAgent",
    docs_url=None, redoc_url=None, openapi_url=None,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def protect_cookie_requests(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}:
        return JSONResponse(status_code=403, content={"detail": "Cross-site request rejected"})
    return await call_next(request)


@app.get("/")
async def root():
    return {
        "name": "EduAgent",
        "status": "running",
    }


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "api-gateway",
    }


@app.get("/catalog")
async def catalog(query: str = Query("", max_length=160), offset: int = Query(0, ge=0, le=100000)):
    async with AsyncSessionLocal() as db:
        return await browse_courses(db, query.strip(), offset=offset)


@app.post("/courses")
async def create_course(
    request: Request,
    x_user_id: UUID = Depends(authenticated_id),
):
    payload = await request.json()

    async with httpx.AsyncClient(
        timeout=10.0
    ) as client:
        try:
            response = await client.post(
                f"{COURSE_SERVICE_URL}/courses",
                json=payload,
                headers={
                    "X-User-Id": str(x_user_id),
                },
            )
        except httpx.RequestError as exc:
            return JSONResponse(
                status_code=502,
                content={
                    "detail": "Course service unavailable",
                    "error": str(exc),
                },
            )

    return JSONResponse(
        status_code=response.status_code,
        content=response.json(),
    )


@app.get("/courses")
async def list_courses(
    x_user_id: UUID = Depends(authenticated_id),
):
    async with httpx.AsyncClient(
        timeout=10.0
    ) as client:
        try:
            response = await client.get(
                f"{COURSE_SERVICE_URL}/courses",
                headers={
                    "X-User-Id": str(x_user_id),
                },
            )
        except httpx.RequestError as exc:
            return JSONResponse(
                status_code=502,
                content={
                    "detail": "Course service unavailable",
                    "error": str(exc),
                },
            )

    return JSONResponse(
        status_code=response.status_code,
        content=response.json(),
    )

app.include_router(
    knowledge_router,
)
app.include_router(accounts_router)
app.include_router(workflows_router)
