"""Measure a published classroom on an existing EduAgent deployment."""

import argparse
import asyncio
import json
from math import ceil
from time import perf_counter
from uuid import uuid4

import httpx


def summarize(values):
    samples = sorted(values)
    if not samples:
        return {"samples": 0}
    return {"samples": len(samples), "p50_ms": samples[ceil(len(samples) * .5) - 1],
            "p95_ms": samples[ceil(len(samples) * .95) - 1]}


async def classroom(client, version):
    headers = {"X-User-Id": str(uuid4())}
    started = perf_counter()
    response = await client.post("/classrooms", headers=headers, json={"version_id": version})
    response.raise_for_status()
    session_ms = round((perf_counter() - started) * 1000)
    session = response.json()["id"]
    started = perf_counter()
    first, total, trace = None, None, None
    async with client.stream("POST", f"/classrooms/{session}/messages", headers=headers, json={"kind": "explain"}) as response:
        response.raise_for_status()
        event = ""
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                event = line[7:]
                if first is None:
                    first = round((perf_counter() - started) * 1000)
            elif line.startswith("data: "):
                if event == "turn.started":
                    trace = json.loads(line[6:])["trace_id"]
                elif event == "turn.completed":
                    total = round((perf_counter() - started) * 1000)
                elif event == "turn.failed":
                    raise ValueError(json.loads(line[6:])["detail"])
    if total is None:
        raise ValueError("Incomplete SSE turn")
    return {"session_ms": session_ms, "sse_first_event_ms": first, "end_to_end_ms": total, "trace_id": trace}


async def service_spans(client, args, trace):
    headers = {"X-User-Id": args.teacher}
    result = await client.get(f"/courses/{args.course_id}/traces/{trace}", headers=headers)
    result.raise_for_status()
    return result.json()


async def main(args):
    async with httpx.AsyncClient(base_url=args.url, timeout=230) as client:
        results = await asyncio.gather(*(classroom(client, args.version_id) for _ in range(args.users)), return_exceptions=True)
        rows = [row for row in results if isinstance(row, dict)]
        report = {key: summarize([row[key] for row in rows]) for key in ("session_ms", "sse_first_event_ms", "end_to_end_ms")}
        report.update(concurrency=args.users, completed=len(rows), errors=[str(error) for error in results if isinstance(error, Exception)])
        if args.course_id and args.teacher:
            details = await asyncio.gather(*(service_spans(client, args, row["trace_id"]) for row in rows))
            spans = [span for trace in details for span in trace["spans"]]
            report["provider_ms"] = summarize([item["latency_ms"] for item in spans if item["operation"].startswith("provider.") and item["latency_ms"] is not None])
            report["checkpoint_db_ms"] = summarize([
                event["data"]["_checkpoint_db_ms"] for trace in details for event in trace["events"]
                if "_checkpoint_db_ms" in event["data"]
            ])
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if len(rows) != args.users:
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version_id", help="Published version UUID")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--users", type=int, default=3)
    parser.add_argument("--course-id")
    parser.add_argument("--teacher")
    asyncio.run(main(parser.parse_args()))
