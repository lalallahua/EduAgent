import json

from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse


def sse(event: str, payload: dict, seq: int | None = None) -> str:
    event_id = f"id: {seq}\n" if seq is not None else ""
    return f"{event_id}event: {event}\ndata: {json.dumps(jsonable_encoder(payload), ensure_ascii=False)}\n\n"


def event_stream(events):
    return StreamingResponse(
        events, media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
