import asyncio
import json
from contextvars import ContextVar
from uuid import UUID

import httpx
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Interval, cast, func, select, text

from services.course_service.app.db.session import AsyncSessionLocal
from services.course_service.app.models.trace import Trace
from services.harness_runtime.app.telemetry import configure_exporter, operation


class Provider(BaseModel):
    name: str
    base_url: str
    model: str
    api_key: SecretStr = SecretStr("")
    input_per_million: float = Field(default=0, ge=0)
    output_per_million: float = Field(default=0, ge=0)


class ProviderSettings(BaseSettings):
    chat_base_url: str = ""
    chat_api_key: SecretStr = SecretStr("")
    chat_model: str = ""
    kimi_model: str = ""
    moonshot_api_key: SecretStr = SecretStr("")
    moonshot_base_url: str = "https://api.moonshot.cn/v1"
    deepseek_model: str = ""
    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_base_url: str = "https://api.deepseek.com"
    provider_rates: dict[str,tuple[float,float]] = {}
    embedding_base_url: str = ""
    embedding_api_key: SecretStr = SecretStr("")
    classroom_candidates: list[Provider] = Field(default_factory=list)
    chat_providers: list[Provider] = Field(default_factory=list)
    provider_daily_calls: int = 200
    otel_exporter_otlp_traces_endpoint: str = ""
    ops_admin_id: UUID = UUID("00000000-0000-0000-0000-000000000001")
    mcp_gateway_url: str = "http://127.0.0.1:8004/protocol/mcp"
    github_mcp_token: SecretStr = SecretStr("")
    github_repository: str = ""
    media_tts_model: str = "qwen3.5-omni-flash"
    media_asr_model: str = "qwen3.8-omni-flash"
    ffmpeg_executable: str = "ffmpeg"
    chromium_executable: str = "chromium"
    classroom_model_tokens: int = 12000

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


settings = ProviderSettings()
configure_exporter(settings.otel_exporter_otlp_traces_endpoint)
current_trace: ContextVar[UUID | None] = ContextVar("trace_id", default=None)
current_actor: ContextVar[UUID | None] = ContextVar("actor_id", default=None)
current_budget: ContextVar[dict | None] = ContextVar("runtime_budget", default=None)


current_candidate: ContextVar[str | None] = ContextVar("classroom_candidate", default=None)


class QuotaExceeded(ValueError):
    pass


TASK_ROUTES = {"outline":"kimi", "slides":"kimi", "paper":"kimi", "review":"deepseek",
               "math":"deepseek", "code":"deepseek", "knowledge":"deepseek", "reflection":"deepseek"}


def providers(task="chat") -> list[Provider]:
    if selected := current_candidate.get():
        return [next(item for item in settings.classroom_candidates if item.name == selected)]
    primary = settings.chat_providers or [Provider(
        name="primary", model=settings.chat_model,
        base_url=settings.chat_base_url or settings.embedding_base_url,
        api_key=settings.chat_api_key if settings.chat_api_key.get_secret_value() else settings.embedding_api_key,
    )]
    route = TASK_ROUTES.get(task)
    if route == "kimi" and settings.moonshot_api_key:
        preferred = Provider(name=route, model=settings.kimi_model, api_key=settings.moonshot_api_key,
                             base_url=settings.moonshot_base_url)
    elif route == "deepseek" and settings.deepseek_api_key:
        preferred = Provider(name=route, model=settings.deepseek_model, api_key=settings.deepseek_api_key,
                             base_url=settings.deepseek_base_url)
    else:
        return primary
    return [preferred, *primary]


def cost_of(item, prompt, completion):
    rates = settings.provider_rates.get(item.model, (item.input_per_million, item.output_per_million))
    return (prompt*rates[0]+completion*rates[1])/1_000_000 if any(rates) else None


async def enforce_quota(actor):
    if actor is None:
        return
    async with AsyncSessionLocal() as db:
        count = await db.scalar(select(func.count(Trace.id)).where(
            Trace.actor_id == actor, Trace.trace_type == "provider",
            Trace.started_at >= func.now() - cast(text("'1 day'"), Interval),
        ))
    if count >= settings.provider_daily_calls:
        raise QuotaExceeded("Daily model request quota reached")


def transient(exc: Exception) -> bool:
    return isinstance(exc, httpx.TransportError) or (
        isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {429, 500, 502, 503, 504}
    )


async def complete(
    system, data, *, structured=False, trace_id=None, actor_id=None, max_output_tokens=4000,
    thinking_budget: int | None = None, tools=None, images=None, task="chat", on_delta=None,
):
    trace_id = trace_id or current_trace.get()
    actor = actor_id or current_actor.get()
    budget = current_budget.get()
    await enforce_quota(actor)
    remaining = budget["token_limit"] - budget["tokens"] if budget else 12000
    if remaining <= 0:
        raise QuotaExceeded("Run token budget reached")
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]
    if images:
        messages[1]["content"] = [{"type": "text", "text": messages[1]["content"]},
                                  *({"type": "image_url", "image_url": {"url": url}} for url in images)]
    available = providers("vision" if images else "tools" if tools else task)
    output_limit = min(remaining, max_output_tokens)
    for index, item in enumerate(available):
        emitted = False
        try:
            async with operation(trace_id, "provider", "provider.chat", {
                "provider": item.name, "model": item.model, "traffic": "chat", "task":task,
            }, actor) as record:
                body = {"model": item.model, "messages": messages, "max_tokens": output_limit}
                if item.name in ("kimi","deepseek"):
                    body["thinking"] = {"type":"disabled"}
                if tools:
                    body.update(tools=tools, tool_choice="required")
                if structured:
                    body["response_format"] = {"type": "json_object"}
                if thinking_budget is not None and item.model in {"qwen4-max", "qwen4-35b-a3b"}:
                    body["thinking_budget"] = thinking_budget
                headers = {"Authorization": "Bearer " + item.api_key.get_secret_value()}
                # An upstream may keep the socket alive indefinitely without a usable answer.
                deadline = 105 if output_limit > 4000 else 70
                if on_delta and index + 1 < len(available):
                    deadline = 35
                async with asyncio.timeout(deadline), httpx.AsyncClient(timeout=deadline) as client:
                    url = item.base_url.rstrip("/") + "/chat/completions"
                    if on_delta is None:
                        response = await client.post(url, headers=headers, json=body)
                        response.raise_for_status()
                        output = response.json()
                        if not output or not output.get("choices"):
                            raise httpx.RemoteProtocolError("Model returned no choices")
                    else:
                        body.update(stream=True, stream_options={"include_usage": True})
                        parts, usage, finish = [], {}, None
                        async with client.stream("POST", url, headers=headers, json=body) as response:
                            response.raise_for_status()
                            async for line in response.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                packet = line[5:].strip()
                                if packet == "[DONE]":
                                    break
                                chunk = json.loads(packet)
                                if chunk.get("error"):
                                    raise ValueError(chunk["error"]["message"])
                                usage = chunk.get("usage") or usage
                                for choice in chunk.get("choices", []):
                                    finish = choice.get("finish_reason") or finish
                                    if piece := choice["delta"].get("content"):
                                        parts.append(piece)
                                        emitted = True
                                        if budget is not None:
                                            budget["streamed"] = True
                                        await on_delta(piece)
                        if not finish:
                            raise ValueError("Classroom stream paused. Resume the run from the conversation panel.")
                        output = {"usage":usage, "choices":[{"message":{"content":"".join(parts)}, "finish_reason":finish}]}
                choice = output["choices"][0]
                usage = output.get("usage") or {}
                prompt = usage.get("prompt_tokens", 0)
                completion = usage.get("completion_tokens", 0)
                record.update(tokens=prompt + completion, prompt_tokens=prompt, completion_tokens=completion,
                              provider=item.name, model=item.model, finish_reason=choice.get("finish_reason"),
                              cost=cost_of(item,prompt,completion), task=task)
                if budget:
                    budget["tokens"] += record["tokens"]
                    if budget["tokens"] > budget["token_limit"]:
                        raise QuotaExceeded("Run token budget reached")
                if tools:
                    return [call["function"] for call in choice["message"].get("tool_calls") or []]
                return choice["message"]["content"]
        except (httpx.TransportError, httpx.HTTPStatusError, TimeoutError) as exc:
            if emitted or index == len(available) - 1 or not (isinstance(exc, TimeoutError) or transient(exc)):
                raise
