import asyncio
import json
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pydantic import BaseModel, Field

from services.harness_runtime.app.providers import (
    current_actor,
    current_budget,
    current_trace,
    settings,
)
from services.harness_runtime.app.telemetry import operation


class Search(BaseModel):
    query: str = Field(min_length=1, max_length=1500)
    top_k: int = Field(default=4, ge=1, le=8)


class Source(BaseModel):
    evidence_id: UUID


class Empty(BaseModel):
    pass


class Issue(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=12000)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: type[BaseModel]
    roles: tuple[str, ...]
    remote: str | None = None
    approval: bool = False


TOOLS = {
    item.name: item for item in (
        Tool("learning.history", "Recall relevant concepts, prior mistakes and performance across my courses.", Search, ("student",), "learning_history"),
        Tool("scene.related", "Read nearby slide summaries and examples for comparison.", Empty, ("student",)),
        Tool("scene.current", "Read the current classroom scene title and type.", Empty, ("student",)),
        Tool("scene.resume_point", "Read the saved playback position for this slide.", Empty, ("student",)),
        Tool("knowledge.search_course", "Search indexed course excerpts.", Search, ("teacher", "student"), "search_course_material"),
        Tool("knowledge.get_source", "Read one course source.", Source, ("teacher", "student"), "get_course_source"),
        Tool("github.read_repo", "Read the configured external GitHub repository.", Empty, ("teacher",), "read_github_repository"),
        Tool("github.create_issue", "Create an issue in the configured GitHub repository.", Issue, ("teacher",), "create_github_issue", True),
    )
}


async def discover():
    async with (
        streamablehttp_client(settings.mcp_gateway_url, timeout=timedelta(seconds=8)) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return {tool.name: tool.inputSchema for tool in (await session.list_tools()).tools}


async def call_tool(name, args, *, role, course_id=None, owner_id=None,
                    scene=None, related=None, resume_point=None, approved=False, trace_id=None, actor=None):
    tool = TOOLS[name]
    if role not in tool.roles or (tool.approval and not approved):
        raise PermissionError("This tool requires teacher approval")
    args = tool.input_schema.model_validate(args).model_dump(mode="json")
    budget = current_budget.get()
    if budget is not None:
        if budget["tools"] >= budget["tool_limit"]:
            raise ValueError("Run tool budget reached")
        budget["tools"] += 1
    trace_id = trace_id or current_trace.get()
    actor = actor or current_actor.get()
    source = "mcp" if tool.remote else "local"
    print(f"[learn.tool] trace={trace_id} name={name} source={source}", flush=True)
    async with operation(trace_id, "tool", "tool." + name, {
        "source": source, "tool": name,
        **({"mcp_tool": tool.remote} if tool.remote else {}),
        "arguments": args, "approved": approved,
    }, actor) as record:
        if tool.remote:
            if name == "learning.history":
                args["owner_id"] = str(owner_id)
            if name.startswith("knowledge."):
                args = {**args, "course_id": str(course_id), "owner_id": str(owner_id)}
            async with (
                asyncio.timeout(24),
                streamablehttp_client(settings.mcp_gateway_url) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                response = await session.call_tool(tool.remote, args)
            if response.isError:
                raise ValueError(response.content[0].text)
            data = response.structuredContent if response.structuredContent is not None else json.loads(response.content[0].text)
        elif name == "scene.related":
            data = {"slides": related}
        elif name == "scene.resume_point":
            data = resume_point
        else:
            data = {key: scene[key] for key in ("id", "title", "type")}
        record["result"] = {"matches": len(data["memories"])} if name == "learning.history" else data
        return data
