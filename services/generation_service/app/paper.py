from collections import defaultdict
from uuid import UUID

from sqlalchemy import select

from services.course_service.app.db.session import AsyncSessionLocal
from services.knowledge_service.app.models.knowledge import EvidenceRef, Material, MaterialChunk


async def paper_excerpts(course_id: UUID, owner_id: UUID, material_ids: list[UUID]) -> list[dict]:
    query = (
        select(MaterialChunk.material_id, MaterialChunk.id)
        .join(Material, Material.id == MaterialChunk.material_id)
        .join(EvidenceRef, EvidenceRef.chunk_id == MaterialChunk.id)
        .where(Material.course_id == course_id, Material.owner_id == owner_id,
               Material.status == "ready", Material.id.in_(material_ids))
        .order_by(MaterialChunk.material_id, MaterialChunk.chunk_index)
        .distinct()
    )
    # Preserve the source order while taking excerpts across each document.
    async with AsyncSessionLocal() as db:
        groups = defaultdict(list)
        for material_id, chunk_id, _ in (await db.execute(query.add_columns(MaterialChunk.chunk_index))).all():
            groups[material_id].append(chunk_id)
        if set(groups) != set(material_ids):
            raise ValueError("Select processed paper materials from this course with readable text.")
        budget = max(1, 32 // len(groups))
        selected = []
        for material_id in material_ids:
            chunks = groups[material_id]
            count = min(len(chunks), budget)
            selected.extend(chunks[round(index * (len(chunks) - 1) / max(1, count - 1))]
                            for index in range(count))
        rows = await db.execute(
            select(MaterialChunk, EvidenceRef, Material.original_filename)
            .join(Material, Material.id == MaterialChunk.material_id)
            .join(EvidenceRef, EvidenceRef.chunk_id == MaterialChunk.id)
            .where(MaterialChunk.id.in_(selected))
            .order_by(EvidenceRef.id)
        )
        excerpts = {}
        for chunk, evidence, filename in rows:
            excerpts.setdefault(chunk.id, {
                "chunk_id": chunk.id, "material_id": chunk.material_id, "evidence_id": evidence.id,
                "source_filename": filename, "page_no": chunk.page_no, "section": chunk.section,
                "text": chunk.text[:1100], "locator": evidence.locator,
            })
    return [excerpts[chunk_id] for chunk_id in selected if chunk_id in excerpts]


async def source_figures(document, evidence):
    """Render a cited original page when the model requests a figure."""
    from base64 import b64encode
    from io import BytesIO
    from pathlib import Path
    from asyncio import to_thread
    import pypdfium2 as pdfium
    from PIL import Image
    from services.knowledge_service.app.models.knowledge import Asset
    from services.knowledge_service.app.services.storage import object_storage

    def encode(content, ext, number):
        if ext==".pdf":
            with pdfium.PdfDocument(content) as pdf:
                page=pdf[number-1]
                image=page.render(scale=1140/max(page.get_size())).to_pil().copy()
        else:
            image=Image.open(BytesIO(content))
        image.thumbnail((1080,1080))
        buf=BytesIO()
        image.convert("RGB").save(buf,"JPEG",quality=88)
        return "data:image/jpeg;base64,"+b64encode(buf.getvalue()).decode()

    rows={item["index"]:item for item in evidence}
    files={}
    for lesson in document["lessons"]:
        for slide in lesson["slides"]:
            if slide.get("layout")!="paper_figure":
                continue
            for index in slide.get("evidence",lesson.get("evidence",[])):
                row=rows.get(index)
                if not row or not row.get("material_id"):
                    continue
                ext=Path(row["source_filename"]).suffix.lower()
                if ext not in {".pdf",".png",".jpg",".jpeg",".webp"} or ext==".pdf" and not row.get("page_no"):
                    continue
                key=UUID(row["material_id"])
                if key not in files:
                    async with AsyncSessionLocal() as db:
                        storage=await db.scalar(select(Asset.storage_key).join(Material,Material.asset_id==Asset.id).where(Material.id==key))
                    files[key]=await object_storage.get_bytes(key=storage)
                yield slide["title"],await to_thread(encode,files[key],ext,row.get("page_no"))
                break
