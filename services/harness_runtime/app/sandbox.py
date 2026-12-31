"""Single execution boundary for project compilation and learner runs."""
import asyncio
import json
from os import getenv
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

DRIVER = Path(__file__).resolve().parents[1] / "workspace_runner.cjs"


class Case(BaseModel):
    name: str
    input: object
    expected: object


class Configuration(BaseModel):
    entry: str
    files: dict[str, str]
    tests: list[Case] = Field(min_length=1, max_length=8)
    stages: dict[str, list[str]] = Field(default_factory=dict)
    preview: str | None = None


def same_result(actual, expected):
    """JSON treats booleans as distinct from numbers, even in nested results."""
    if isinstance(actual, dict):
        return (isinstance(expected, dict) and actual.keys() == expected.keys()
                and all(same_result(value, expected[key]) for key, value in actual.items()))
    if isinstance(actual, list):
        return (isinstance(expected, list) and len(actual) == len(expected)
                and all(same_result(a, b) for a, b in zip(actual, expected, strict=True)))
    return isinstance(actual, bool) == isinstance(expected, bool) and actual == expected


async def execute(files, config, action, command):
    image = getenv("EDUAGENT_WORKSPACE_IMAGE", "node:22-alpine")
    name = "eduagent-workspace-" + uuid4().hex
    request = {"files": files, "entry": config.entry}
    if action == "command":
        request["command"] = command
    else:
        tests = config.tests[:1] if action == "preview" else config.tests
        request["tests"] = [{"name": item.name, "input": item.input} for item in tests]
    process = await asyncio.create_subprocess_exec(
        "docker", "run", "--rm", "-i", "--pull=never", "--name", name, "--network=none",
        "--read-only", "--tmpfs", "/tmp:rw,nosuid,size=16m,mode=1777", "--user", "1000:1000",
        "--cap-drop=ALL", "--security-opt", "no-new-privileges", "--pids-limit", "32",
        "--memory", "128m", "--cpus", "0.60", image, "node", "-e", DRIVER.read_text(encoding="utf-8"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(json.dumps(request).encode()), timeout=25)
    except (TimeoutError, asyncio.CancelledError):
        cleanup = await asyncio.create_subprocess_exec("docker", "rm", "-f", name,
                                                       stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await cleanup.wait()
        await process.wait()
        raise
    if process.returncode:
        raise HTTPException(503, "The project execution environment is unavailable")
    result = json.loads(stdout)
    if action == "command":
        return result
    checks = []
    for report, test in zip(result["checks"], tests, strict=True):
        try:
            actual = json.loads(report["actual"]) if report["actual"] else None
        except json.JSONDecodeError:
            report.update(actual=None, stderr="The entry function must return a JSON value")
            actual = None
        checks.append({**report, "actual": actual, "input": test.input, "expected": test.expected,
                       "passed": not report["exit"] and report["actual"] is not None and same_result(actual, test.expected)})
    return {"checks": checks, "passed": all(item["passed"] for item in checks)}


