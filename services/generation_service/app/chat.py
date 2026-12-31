from asyncio import sleep

import httpx

from services.harness_runtime.app.providers import complete as provider_complete


async def complete(system, data, *, structured=False, trace_id=None, actor_id=None, max_output_tokens=4000, task="chat"):
    for delay in (8, 16, None):
        try:
            return await provider_complete(
                system, data, structured=structured, trace_id=trace_id, actor_id=actor_id,
                max_output_tokens=max_output_tokens, task=task, thinking_budget=2048 if structured else None,
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429 or delay is None:
                raise
            retry_after = exc.response.headers.get("Retry-After", "")
            if retry_after.isdecimal():
                delay = int(retry_after)
                if delay > 30:
                    raise
            await sleep(delay)
