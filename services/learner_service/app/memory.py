"""Memory is a separate learning projection. Scores remain assessment evidence."""
import asyncio
import logging
from typing import Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import text
from services.course_service.app.db.session import AsyncSessionLocal
from services.knowledge_service.app.services.embeddings import get_embedding_provider
from services.harness_runtime.app.providers import complete
from services.generation_service.app.skill_prompts import read_skill


LIFETIME={"preference":180,"goal":90,"episode":30,"misconception":60,"progress":60}


async def remember(db,actor,course,scene,topic,kind,slot,body,origin,axis=""):
    if kind=="preference":
        axis=axis or "method"
        slot=axis
        await db.execute(text("SELECT id FROM users WHERE id=:a FOR UPDATE"),dict(a=actor))
        await db.execute(text("""UPDATE learning_memories SET retired=now(),embedding=null
            WHERE actor=:a AND kind='preference' AND retired IS NULL AND
            coalesce(nullif(axis,''),'method')=:axis AND (course<>:c OR slot<>:axis)"""),
            dict(a=actor,c=course,axis=slot))
    await db.execute(text("""INSERT INTO learning_memories(actor,course,scene,topic,kind,slot,body,origin,axis,expires)
        VALUES (:a,:c,:s,:topic,:k,:slot,:body,:origin,:axis,now()+make_interval(days=>:days))
        ON CONFLICT(actor,course,kind,slot) DO UPDATE SET body=excluded.body,updated=now(),
        topic=excluded.topic,scene=excluded.scene,embedding=null,encoder=null,origin=excluded.origin,
        axis=excluded.axis,retired=null,expires=excluded.expires"""),
        dict(a=actor,c=course,s=scene,topic=topic,k=kind,slot=slot,body=body,origin=origin,axis=axis,days=LIFETIME[kind]))


async def recall(student, query, top_k=3):
    async with AsyncSessionLocal() as db:
        provider=get_embedding_provider()
        encoder=provider.name+"/"+provider.model
        pending=list(await db.execute(text("""SELECT id,topic,body,updated FROM learning_memories
            WHERE actor=:a AND retired IS NULL AND expires>now() AND encoder IS DISTINCT FROM :e
            ORDER BY (kind='preference') DESC, updated DESC LIMIT 8"""),dict(a=student,e=encoder)))
        if not pending and not await db.scalar(text("SELECT 1 FROM learning_memories WHERE actor=:a AND retired IS NULL AND expires>now() LIMIT 1"),{"a":student}):
            return []
        await db.commit()
        try:
            async with asyncio.timeout(6):
                vector,*vectors=await provider.embed([query,*[r.topic+" "+r.body for r in pending]])
        except (TimeoutError, httpx.HTTPError, RuntimeError) as exc:
            logging.getLogger(__name__).warning("Memory embedding unavailable (%s)", type(exc).__name__)
            # Do not infer topic similarity when vectors are unavailable.
            rows = await db.execute(text("""SELECT topic, body FROM learning_memories
                WHERE actor=:a AND kind='preference' AND retired IS NULL AND expires>now()
                ORDER BY updated DESC LIMIT :n"""), dict(a=student, n=top_k))
            return [{"concept": r.topic, "kind": "preference", "note": r.body, "similarity": None,
                     "mastery": None, "attempts": 0, "mistakes": []} for r in rows]
        for row,embedding in zip(pending,vectors,strict=True):
            await db.execute(text("""UPDATE learning_memories SET embedding=cast(:v AS vector),encoder=:e
                WHERE id=:id AND updated=:stamp AND retired IS NULL AND expires>now()"""),dict(v=str(embedding),e=encoder,id=row.id,stamp=row.updated))
        await db.commit()
        rows=await db.execute(text("""WITH found AS (
            SELECT m.*,s.snapshot,1-(m.embedding <=> cast(:v AS vector)) AS sim,
                   1/(1+extract(epoch FROM now()-m.updated)/2592000) AS freshness
            FROM learning_memories m LEFT JOIN student_concept_mastery s
            ON m.kind='progress' AND s.student_id=m.actor AND s.course_id=m.course AND s.concept_key=m.slot
            WHERE m.actor=:a AND m.encoder=:e AND m.retired IS NULL AND m.expires>now())
            SELECT * FROM found WHERE (sim>=.52 OR kind='preference')
            ORDER BY sim*.55+freshness*.3+CASE WHEN kind='preference' THEN .3
                WHEN kind='misconception' THEN .2 ELSE (1-coalesce((snapshot->>'mastery')::float,.5))*.2 END DESC LIMIT :n"""),
            dict(v=str(vector),a=student,e=encoder,n=top_k))
        return [{"concept":row.topic,"kind":row.kind,"note":row.body,
                 "similarity":round(row.sim,3),
                 "mastery":(row.snapshot or {}).get("mastery"),"attempts":(row.snapshot or {}).get("attempts",0),
                 "mistakes":[row.body] if row.kind=="misconception" or row.kind=="progress" and row.snapshot and row.snapshot["recent_errors"] else []}
                for row in rows]


class Insight(BaseModel):
    kind: Literal["preference","misconception","goal","episode","skip"]
    note: str = Field(max_length=260)
    axis: Literal["method","pace","detail","language","interaction"] = "method"


async def consolidate(ctx):
    async with AsyncSessionLocal.begin() as db:
        await db.execute(text("DELETE FROM memory_inbox WHERE attempts>=2"))
        row=(await db.execute(text("""UPDATE memory_inbox SET attempts=attempts+1
            WHERE trace=(SELECT trace FROM memory_inbox WHERE attempts<2 ORDER BY queued LIMIT 1
                FOR UPDATE SKIP LOCKED) RETURNING *"""))).first()
        if not row:
            return
        slot=" ".join(row.topic.casefold().split())
        previous = dict((await db.execute(text("""SELECT kind||axis, body FROM learning_memories
            WHERE actor=:a AND retired IS NULL AND expires>now() AND origin='inferred'
            AND ((course=:c AND slot=:slot) OR kind='preference')"""),
            dict(a=row.actor,c=row.course,slot=slot))).all())
    guides=["memory-extraction","memory-consolidation"]
    prompt="\n".join(read_skill(name) for name in guides)
    raw=await complete(prompt+' Output exactly one JSON object {"kind":"preference","note":"...","axis":"method"} with keys kind, note and axis. Choose kind from preference, goal, misconception, episode or skip.' ,
        {"topic":row.topic,"learner_statement":row.statement,"previous_for_context_only":previous},structured=True,task="reflection",
        actor_id=row.actor,trace_id=row.trace,max_output_tokens=400)
    insight=Insight.model_validate_json(raw)
    async with AsyncSessionLocal.begin() as db:
        pending=await db.scalar(text("DELETE FROM memory_inbox WHERE trace=:id RETURNING actor"),{"id":row.trace})
        if pending and insight.kind!="skip":
            if insight.kind=="misconception" and await db.scalar(text("""
                SELECT 1 FROM learning_events WHERE student_id=:a AND course_id=:c AND concept_key=:slot
                AND created_at>:queued AND score>=.8 AND detail->>'phase' IN ('retest','transfer') LIMIT 1
            """),dict(a=row.actor,c=row.course,slot=slot,queued=row.queued)):
                return
            await remember(db,row.actor,row.course,row.scene,row.topic,insight.kind,slot,
                           insight.note,"inferred",insight.axis if insight.kind=="preference" else "")
