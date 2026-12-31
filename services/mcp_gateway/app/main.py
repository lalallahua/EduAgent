from uuid import UUID

import httpx
from fastapi.encoders import jsonable_encoder
from mcp.server.fastmcp import FastMCP
from sqlalchemy import select

from services.course_service.app.db.session import AsyncSessionLocal
from services.harness_runtime.app.providers import settings
from services.knowledge_service.app.models.knowledge import EvidenceRef, Material, MaterialChunk
from services.knowledge_service.app.services.access import readable_material
from services.knowledge_service.app.services.search_service import search_course
from services.learner_service.app.memory import recall

mcp = FastMCP("EduAgent Course Capabilities", stateless_http=True, json_response=True)


@mcp.tool()
async def learning_history(owner_id: UUID, query: str, top_k: int = 3) -> dict:
    """Read this learner's relevant past learning outcomes."""
    return {"memories": await recall(owner_id, query, top_k)}


@mcp.tool()
async def search_course_material(course_id: UUID, owner_id: UUID, query: str, top_k: int = 4) -> dict:
    """Find citation-ready excerpts in the course's indexed materials."""
    rows = await search_course(course_id=course_id, owner_id=owner_id, query=query, top_k=top_k)
    return {"evidence": jsonable_encoder(rows)}


@mcp.tool()
async def get_course_source(course_id: UUID, owner_id: UUID, evidence_id: UUID) -> dict:
    """Read the original indexed excerpt and its source locator."""
    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(EvidenceRef, MaterialChunk, Material)
            .join(MaterialChunk, MaterialChunk.id == EvidenceRef.chunk_id)
            .join(Material, Material.id == MaterialChunk.material_id)
            .where(EvidenceRef.id == evidence_id, Material.course_id == course_id, readable_material(owner_id))
        )).one_or_none()
    if row is None:
        raise ValueError("Course source not found")
    evidence, chunk, material = row
    return jsonable_encoder({
        "evidence_id": evidence.id, "material_id": material.id, "text": chunk.text,
        "page_no": chunk.page_no, "section": chunk.section, "locator": evidence.locator,
    })


async def github_request(method, path="", body=None):
    if not settings.github_repository:
        raise ValueError("Configure GITHUB_REPOSITORY to use GitHub tools")
    token = settings.github_mcp_token.get_secret_value()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "EduAgent-MCP"}
    if token:
        headers["Authorization"] = "Bearer " + token
    async with httpx.AsyncClient(timeout=16) as client:
        response = await client.request(
            method, "https://api.github.com/repos/" + settings.github_repository + path,
            headers=headers, json=body,
        )
        response.raise_for_status()
    return response.json()


@mcp.tool()
async def read_github_repository() -> dict:
    """Read live metadata about the configured external GitHub repository."""
    repo = await github_request("GET")
    return {name: repo[name] for name in ("full_name", "html_url", "description", "default_branch", "updated_at")}


@mcp.tool()
async def create_github_issue(title: str, body: str) -> dict:
    """Create a teacher-approved issue in the configured external GitHub repository."""
    if not settings.github_mcp_token.get_secret_value():
        raise ValueError("GitHub write credentials are not configured")
    issue = await github_request("POST", "/issues", {"title": title, "body": body})
    return {name: issue[name] for name in ("number", "html_url", "title")}


app = mcp.streamable_http_app()
