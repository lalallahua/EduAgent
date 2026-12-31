"""Embed only the caller's accessible content. Updated text gets a new fingerprint."""
from hashlib import sha256
from sqlalchemy import text
from services.course_service.app.db.session import AsyncSessionLocal
from .embeddings import get_embedding_provider


def fingerprint(body):
    return sha256(body.encode()).hexdigest()


async def vectors(actor, texts):
    provider=get_embedding_provider()
    encoder=provider.name+"/"+provider.model
    docs={fingerprint(t):t for t in texts}
    params=dict(a=actor,e=encoder,keys=list(docs))
    async with AsyncSessionLocal() as db:
        found=set((await db.scalars(text("""SELECT fingerprint FROM study_vectors
            WHERE actor=:a AND encoder=:e AND fingerprint=ANY(:keys)"""),params)).all())
    missing=[key for key in docs if key not in found]
    if missing:
        encoded=await provider.embed([docs[key] for key in missing])
        async with AsyncSessionLocal.begin() as db:
            await db.execute(text("""INSERT INTO study_vectors(actor,encoder,fingerprint,embedding)
                VALUES(:a,:e,:k,cast(:v AS vector)) ON CONFLICT DO NOTHING"""),
                [dict(a=actor,e=encoder,k=k,v=str(v)) for k,v in zip(missing,encoded,strict=True)])
            await db.execute(text("""DELETE FROM study_vectors WHERE actor=:a AND created<now()-interval '30 days'
                AND fingerprint<>ALL(:keys)"""),dict(a=actor,keys=list(docs)))
    return params


async def distances(actor, rows, vector):
    texts=[r["title"]+"\n"+r["text"] for r in rows]
    params=await vectors(actor,texts)
    async with AsyncSessionLocal() as db:
        scores=dict((await db.execute(text("""SELECT fingerprint,embedding <=> cast(:v AS vector)
            FROM study_vectors WHERE actor=:a AND encoder=:e AND fingerprint=ANY(:keys)"""),
            {**params,"v":str(vector)})).all())
    for row,body in zip(rows,texts,strict=True):
        d=scores[fingerprint(body)]
        row.update(distance=d,similarity=1-d)


async def semantic_pairs(actor, labels):
    if len(labels)<2:
        return []
    docs={fingerprint(t):t for t in labels}
    params=await vectors(actor,labels)
    async with AsyncSessionLocal() as db:
        rows=await db.execute(text("""WITH pool AS MATERIALIZED (
            SELECT fingerprint,embedding FROM study_vectors
            WHERE actor=:a AND encoder=:e AND fingerprint=ANY(:keys))
            SELECT x.fingerprint,y.fingerprint,1-(x.embedding <=> y.embedding) AS score
            FROM pool x JOIN pool y ON x.fingerprint<y.fingerprint
            WHERE x.embedding <=> y.embedding <=.23 ORDER BY score DESC"""),params)
        return [(docs[x],docs[y],round(score,3)) for x,y,score in rows]
