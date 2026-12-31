from asyncio import Semaphore, to_thread
from json import dumps, loads
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from minio.error import S3Error

from services.export_service.app.ppt.document import LEGACY_SKILLS, lesson_deck
from services.knowledge_service.app.services.storage import object_storage

render_slot = Semaphore(1)


def preview_prefix(job_id, skill):
    return f"exports/{job_id}/previews/{skill}"


def _render_pages(pptx):
    with TemporaryDirectory(prefix="eduagent-ppt-preview-") as directory:
        work = Path(directory)
        (work / "deck.pptx").write_bytes(pptx)
        run(
            ["docker", "run", "--rm", "--network", "none",
             "--mount", f"type=bind,source={work},destination=/work", "eduagent-ppt-preview",
             "sh", "-c", ("libreoffice -env:UserInstallation=file:///tmp/lo --headless "
             "--convert-to pdf --outdir /work /work/deck.pptx && "
             "pdftoppm -png -scale-to 1440 /work/deck.pdf /work/slide")],
            capture_output=True, timeout=90, check=True,
        )
        return [file.read_bytes() for file in sorted(work.glob("slide-*.png"))]


async def load_preview(job, skill, artifact):
    prefix = preview_prefix(job.id, skill)
    index = f"{prefix}/slides.json"
    try:
        return loads(await object_storage.get_bytes(key=index))
    except S3Error as error:
        if error.code != "NoSuchKey":
            raise

    async with render_slot:
        data = await object_storage.get_bytes(key=artifact["key"])
        images = await to_thread(_render_pages, data)
        titles = [page.title for page in lesson_deck(job.document, legacy=skill in LEGACY_SKILLS).pages]
        slides = []
        for number, (title, image) in enumerate(zip(titles, images, strict=True), 1):
            await object_storage.put_bytes(key=f"{prefix}/{number}.png", data=image, content_type="image/png")
            slides.append({"number": number, "title": title})
        result = {"slides": slides}
        await object_storage.put_bytes(key=index, data=dumps(result, ensure_ascii=False).encode(),
                                       content_type="application/json")
        return result
