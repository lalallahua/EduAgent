import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from services.export_service.app.formats import html_document
from services.harness_runtime.app.providers import settings


async def invoke(*command):
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, errors = await process.communicate()
    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise
    if process.returncode:
        raise RuntimeError(errors.decode(errors="replace"))


async def render_video(doc, output):
    with TemporaryDirectory(prefix="eduagent-render-") as folder:
        directory = Path(folder)
        lines = []
        for index, scene in enumerate(doc["scenes"]):
            frame = f"scene-{index}"
            (directory / f"{frame}.html").write_text(html_document(doc, scene=scene), encoding="utf-8")
            lines.extend([f"file '{frame}.png'", "duration " + ("6" if scene["type"] == "quiz" else "4")])
        lines.append(f"file '{frame}.png'")
        schedule = directory / "scenes.txt"
        schedule.write_text("\n".join(lines) + "\n")
        await invoke("node", str(Path(__file__).with_name("frames.cjs")), str(directory), settings.chromium_executable)
        await invoke(
            settings.ffmpeg_executable, "-hide_banner", "-loglevel", "error", "-y", "-threads", "2",
            "-f", "concat", "-safe", "1", "-i", str(schedule),
            "-c:v", "libx264", "-threads", "2", "-vf", "fps=24,format=yuv420p",
            "-movflags", "+faststart", str(output),
        )
