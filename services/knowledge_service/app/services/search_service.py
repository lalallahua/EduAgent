import math
import re
import unicodedata
from collections import Counter
from uuid import UUID

from sqlalchemy import Integer, func, or_, select

from services.knowledge_service.app.db.session import AsyncSessionLocal
from services.knowledge_service.app.models.knowledge import (
    EvidenceRef,
    Material,
    MaterialChunk,
    MaterialEmbedding,
)
from services.knowledge_service.app.services.access import readable_material
from services.knowledge_service.app.services.embeddings import get_embedding_provider


def terms(text):
    """Preserve technical identifiers and tokenize Chinese without requiring a database extension."""
    tokens = []
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("−","-")
    # A coordinate carries more information than its individual components.
    number = r"[+-]?\d+(?:\.\d+)?"
    for pair in re.findall(rf"[\[(]\s*({number}\s*(?:,\s*{number}\s*)+)[\])]", normalized):
        tokens.append(",".join(value.strip() for value in pair.split(",")))
    for part in re.findall(r"[一-鿿]+|[+-]?\d+\.\d+|[+-]\d+|[a-z0-9_]+", normalized):
        if len(part) > 1 and "一" <= part[0] <= "鿿":
            tokens.extend(part[i:i+2] for i in range(len(part)-1))
        else:
            tokens.append(part)
    return tokens


def rank(query, candidates, mode="hybrid"):
    """BM25 on the candidate pool, reciprocal rank fusion, then a coverage/phrase reranker."""
    if mode == "vector":
        return sorted(candidates, key=lambda row: row["distance"])
    words = set(terms(query))
    counts = [Counter(terms(row.get("title","")+" "+row["text"])) for row in candidates]
    n = len(counts)
    if not n:
        return []
    mean = sum(c.total() for c in counts) / n or 1
    df = Counter(token for c in counts for token in c.keys() & words)
    for row, c in zip(candidates, counts, strict=True):
        norm = 1.2 * (0.25 + 0.75 * c.total() / mean)
        row["bm25"] = sum(math.log((n + 1) / (df[w] + 0.5)) * c[w] * 2.2 / (c[w] + norm)
                          for w in c.keys() & words)
        row["rrf"] = 0.0
    dense = sorted(candidates, key=lambda r: r["distance"])
    lexical = sorted(candidates, key=lambda r: -r["bm25"])
    for i, row in enumerate(dense, 1):
        row["rrf"] += 1 / (60 + i)
    for i, row in enumerate(lexical, 1):
        if row["bm25"]:
            row["rrf"] += 1 / (60 + i)
    if mode == "bm25":
        return lexical
    if mode == "rrf":
        return sorted(candidates, key=lambda r: -r["rrf"])
    rare = {w for w in words if any(ch.isdigit() for ch in w) or "_" in w}
    for row, c in zip(candidates, counts, strict=True):
        coverage = len(c.keys() & words) / max(len(words), 1)
        exact = query.strip().casefold() in row["text"].casefold()
        identifiers = len(rare.intersection(c))/max(1,len(rare))
        title = len(words.intersection(terms(row.get("title",""))))/max(1,len(words))
        row["rank_score"] = (.8*row["similarity"] + 4*row["rrf"] + .14*coverage
                             + .16*identifiers + .10*title + .12*exact)
    return sorted(candidates, key=lambda r: -r["rank_score"])


async def search_course(*, course_id: UUID | None, owner_id: UUID, query: str, top_k: int,
                        material_ids: list[UUID] | None = None, mode="hybrid", vector=None) -> list[dict]:
    if material_ids == []:
        return []
    provider = get_embedding_provider()
    if vector is None:
        vector, = await provider.embed([query])
    distance = MaterialEmbedding.embedding.cosine_distance(vector).label("distance")
    stmt = (select(MaterialChunk, EvidenceRef, Material.original_filename, distance)
            .join(Material, MaterialChunk.material_id == Material.id)
            .join(MaterialEmbedding, MaterialEmbedding.chunk_id == MaterialChunk.id)
            .join(EvidenceRef, EvidenceRef.chunk_id == MaterialChunk.id)
            .where(readable_material(owner_id), Material.status == "ready",
                   MaterialEmbedding.provider == provider.name, MaterialEmbedding.model == provider.model))
    if course_id is not None:
        stmt = stmt.where(Material.course_id == course_id)
    if material_ids:
        stmt = stmt.where(Material.id.in_(material_ids))
    pool = max(32, top_k * 5)
    async with AsyncSessionLocal() as db:
        rows = list(await db.execute(stmt.order_by(distance, MaterialChunk.id).limit(pool)))
        if material_ids and len(material_ids) > 1:
            rows.extend(await db.execute(stmt.distinct(Material.id).order_by(Material.id, distance)))
        tokens = list(dict.fromkeys(terms(query)))[:32]
        if tokens and mode != "vector":
            hits = [MaterialChunk.text.icontains(w, autoescape=True) for w in tokens]
            rows.extend(await db.execute(stmt.where(or_(*hits)).order_by(
                sum(func.cast(hit, Integer) for hit in hits).desc(), distance).limit(pool)))
    unique = {}
    for chunk, evidence, name, value in rows:
        unique[chunk.id] = {
            "chunk_id": chunk.id, "material_id": chunk.material_id, "evidence_id": evidence.id,
            "text": chunk.text, "source_filename": name, "page_no": chunk.page_no, "section": chunk.section,
            "distance": float(value), "similarity": 1.0 - float(value), "locator": evidence.locator,
        }
    ranked = rank(query, list(unique.values()), mode)
    if material_ids:
        seen = set()
        first, rest = [], []
        for item in ranked:
            (rest if item["material_id"] in seen else first).append(item)
            seen.add(item["material_id"])
        ranked = first + rest
    return ranked[:top_k]
