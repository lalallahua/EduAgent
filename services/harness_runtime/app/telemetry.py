import asyncio
from contextlib import asynccontextmanager
from time import perf_counter

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from services.course_service.app.tracing.recorder import trace_recorder

provider = TracerProvider(resource=Resource.create({"service.name": "eduagent"}))

def configure_exporter(endpoint: str):
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))

tracer = provider.get_tracer("eduagent.workflows")


@asynccontextmanager
async def operation(parent_id, kind: str, name: str, details: dict, participant=None):
    attrs = {f"eduagent.{key}": value for key, value in details.items()
             if isinstance(value, (str, bool, int, float))}
    if parent_id:
        attrs["eduagent.parent_trace_id"] = str(parent_id)
    started = perf_counter()
    with tracer.start_as_current_span(name, attributes=attrs) as span:
        record = {}
        child = None
        if parent_id or (kind=="provider" and participant):
            child = await trace_recorder.start(
                parent_trace_id=parent_id, actor_id=participant,
                trace_type=kind, source_service="harness-runtime", operation=name, input_json=details,
            )
            span.set_attribute("eduagent.trace_id", str(child))
        try:
            yield record
        except asyncio.CancelledError:
            if child:
                await trace_recorder.failure(trace_id=child, error=InterruptedError("Operation interrupted"))
            raise
        except Exception as exc:
            if child:
                await trace_recorder.failure(trace_id=child, error=exc)
            raise
        else:
            for field, value in record.items():
                if isinstance(value, (str, int, float, bool)):
                    span.set_attribute(f"eduagent.{field}", value)
            if child:
                await trace_recorder.success(trace_id=child, output_json={
                    **record, "elapsed_ms": round((perf_counter() - started) * 1000),
                })
