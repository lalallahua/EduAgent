import os
import runpy
from contextlib import AsyncExitStack
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pptx import Presentation


@pytest.mark.skipif(
    os.getenv("EDUAGENT_PPT_INTEGRATION") != "1",
    reason="Requires a migrated verification PostgreSQL database",
)
async def test_ppt_revision_export_and_classroom_turns(monkeypatch):
    from services.course_service.app.db.session import AsyncSessionLocal
    from services.course_service.app.main import app as course_app
    from services.course_service.app.models.course import Course, CourseVersion, User
    from services.export_service.app.ppt.document import lesson_deck
    from services.export_service.app.ppt.teaching import render_course_ppt
    from services.generation_service.app.main import app as generation_app
    from services.harness_runtime.app.main import app as classroom_app

    owner, course, version = uuid4(), uuid4(), uuid4()
    async with AsyncSessionLocal.begin() as db:
        db.add(User(id=owner, email=f"{owner}@local.test", display_name="Verification"))
        await db.flush()
        db.add(Course(id=course, title="PowerPoint runtime verification", owner_id=owner))
        await db.flush()
        db.add(CourseVersion(id=version, course_id=course, version_no=1))

    async with AsyncExitStack() as stack:
        generation, editor, classroom = [
            await stack.enter_async_context(httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test",
                headers={"X-User-Id": str(owner)},
            )) for app in (generation_app, course_app, classroom_app)
        ]
        base = f"/courses/{course}/versions/{version}"
        pptx = runpy.run_path("tests/unit/test_classroom_ppt.py")["presentation"]()
        fields = {"request_id": str(uuid4()), "locale": "en"}
        uploads = {"file": ("import.pptx", pptx)}
        layouts = await generation.post("/generation/ppt-layouts", files=uploads)
        assert layouts.is_success, layouts.text
        imported = await generation.post(base + "/ppt-import", data=fields, files=uploads)
        assert imported.status_code == 201, imported.text
        again = await generation.post(base + "/ppt-import", data=fields, files=uploads)
        assert again.json() == imported.json()
        [slide] = imported.json()["scene_ids"]
        denied = await generation.post(base + "/ppt-import", data=fields, files=uploads,
                                       headers={"X-User-Id": str(uuid4())})
        assert denied.status_code == 404

        copy = await generation.post(f"/scenes/{slide}/duplicate", json={"base_revision": 1, "locale": "en"})
        assert copy.status_code == 201, copy.text
        copied = copy.json()["id"]
        extra = await generation.post(f"/scenes/{slide}/duplicate", json={"base_revision": 1, "locale": "en"})
        removed = await generation.request(
            "DELETE", "/scenes/" + extra.json()["id"], json={"base_revision": 1}
        )
        assert removed.status_code == 204, removed.text
        moved = await generation.post(f"/scenes/{copied}/position",
                                      json={"base_revision": 1, "locale": "en", "direction": "up"})
        assert moved.is_success, moved.text
        before = (await editor.get(f"/scenes/{slide}")).json()
        before["payload"]["elements"][0]["text"] = "Second slide changed"
        edited = await editor.patch(f"/scenes/{slide}", json={
            "base_revision": 1, "title": "Second slide changed", "payload": before["payload"], "content_locale": "en",
        })
        assert edited.is_success and edited.json()["payload"]["narration_stale"], edited.text
        blocked = await editor.post(base + "/publish")
        assert blocked.status_code == 422, blocked.text

        async def fixture_notes(slides, **kwargs):
            [current] = slides
            current["payload"]["narration"] = "Updated speaker notes for the second slide."

        monkeypatch.setattr("services.generation_service.app.ppt_workspace.narrate_chapter", fixture_notes)
        notes = await generation.post(f"/scenes/{slide}/narration", json={"base_revision": 2, "locale": "en"})
        assert notes.is_success and not notes.json()["payload"]["narration_stale"], notes.text
        published = await editor.post(base + "/publish")
        assert published.is_success, published.text
        document = (await editor.get(base + "/document")).json()
        assert [item["id"] for item in document["scenes"]] == [copied, slide]
        binary, html = render_course_ppt(lesson_deck(document))
        assert any("Updated speaker notes" in page.notes_slide.notes_text_frame.text
                   for page in Presentation(BytesIO(binary)).slides if page.has_notes_slide)
        assert b"Second slide changed" in html

        session = await classroom.post("/classrooms", json={"version_id": str(version), "teacher_style": "examples"})
        assert session.is_success, session.text
        url = "/classrooms/" + session.json()["id"]

        assert session.json()["teacher_style"] == "examples"
        from minio.error import S3Error

        from services.media_service.app import main as media

        audio_files = {}
        synthesized = []

        def missing():
            return S3Error(None, "NoSuchKey", "missing", "lecture", "request", "host")

        async def stat(key):
            if key not in audio_files:
                raise missing()
            return SimpleNamespace(size=len(audio_files[key]))

        async def get_bytes(*, key, offset=0, length=0):
            await stat(key)
            return audio_files[key][offset:offset + length if length else None]

        async def put_bytes(*, key, data, content_type):
            assert content_type == "audio/wav"
            audio_files[key] = data

        async def speak(text, trace_id, actor, details, *, voice):
            synthesized.append((text, voice))
            return media.pcm_wav(bytes(48000), 24000)

        monkeypatch.setattr(media.object_storage, "stat", stat)
        monkeypatch.setattr(media.object_storage, "get_bytes", get_bytes)
        monkeypatch.setattr(media.object_storage, "put_bytes", put_bytes)
        monkeypatch.setattr(media, "synthesize_text", speak)
        long_note = {"body": "课堂笔记" * 6500}
        assert (await classroom.post(url + "/note", json=long_note)).is_success
        lecture = f"{url}/lectures/{copied}"
        playback = lecture + "/audio/0?locale=en"
        assert (await classroom.get(playback)).status_code == 404
        assert not synthesized
        preparation = await classroom.post(lecture + "/prepare?locale=en")
        assert preparation.is_success, preparation.text
        count = len(preparation.json()["paragraphs"])
        assert count > 0 and len(synthesized) == count
        assert all(voice == "Ethan" for _, voice in synthesized)
        assert (await classroom.get(playback)).content == media.pcm_wav(bytes(48000), 24000)
        partial = await classroom.get(playback, headers={"Range": "bytes=1-3"})
        assert partial.status_code == 206 and partial.content == b"IFF"
        assert partial.headers["Content-Range"] == "bytes 1-3/48044"
        assert (await classroom.post(lecture + "/prepare?locale=en")).is_success
        assert len(synthesized) == count
        assert (await classroom.patch(url + "/teacher", json={"teacher_style": "socratic"})).status_code == 404
        assert (await classroom.get(url)).json()["teacher_style"] == "examples"
        assert (await classroom.get(playback)).content == media.pcm_wav(bytes(48000), 24000)

        async def board_fixture(prompt, data, **kwargs):
            import json
            return json.dumps({"message": data["title"], "steps":["Read the slide", "Explain the result"]})

        async def teaching_fixture(prompt, data, **kwargs):
            return "Explaining " + data["title"]

        async def direction_fixture(*args, **kwargs):
            if "remarks" in args[1] and len(args[1]["remarks"])==1:
                return '{"next":"call_agent","agent":"challenge","task":"Give a counterexample"}'
            return '{"next":"stop","focus":"resolved"}' if "remarks" in args[1] else '{"speaker":"teacher","method":"direct","action":"respond","tool":"current","reason":"teach"}'
        monkeypatch.setattr("services.agent_service.app.director.complete", direction_fixture)
        monkeypatch.setattr("services.agent_service.app.graph.complete", board_fixture)
        monkeypatch.setattr("services.agent_service.app.classroom.complete", teaching_fixture)
        first = await classroom.post(url + "/messages", json={
            "kind": "ask", "text": "Draw the idea", "scene_id": copied, "locale": "en", "prefer_board": True,
        })
        assert "turn.completed" in first.text and "Lab template" in first.text, first.text
        moved = await classroom.post(url + "/navigation", json={"direction": "next"})
        assert moved.is_success, moved.text
        assert (await classroom.get(url + "/note")).json() == long_note
        stale = await classroom.post(url + "/messages", json={"kind": "ask", "text": "What is it?", "scene_id": copied})
        assert stale.status_code == 409, stale.text
        second = await classroom.post(url + "/messages", json={
            "kind": "ask", "text": "Explain the current page", "scene_id": slide, "locale": "en",
        })
        assert "turn.completed" in second.text and "Second slide changed" in second.text, second.text

        # Interrupt the second role after the first completed and a draft changed concurrently.
        from services.agent_service.app.models import ClassroomSession
        from uuid import UUID
        speakers = []

        async def discussion(prompt, data, **kwargs):
            speakers.append(data["speaker"])
            if len(speakers) == 1:
                async with AsyncSessionLocal.begin() as other:
                    room = await other.get(ClassroomSession, UUID(session.json()["id"]))
                    room.state = {slide: {"draft": "preserve concurrent edit"}}
                return "First argument."
            if len(speakers) == 2:
                raise ValueError("simulated peer interruption")
            assert data["peer"] == [{"agent":"analysis","said":"First argument."}]
            return "Counterexample."

        monkeypatch.setattr("services.agent_service.app.classroom.complete", discussion)
        broken = await classroom.post(url + "/messages", json={"kind": "debate", "locale": "en", "text": "Compare"})
        assert "turn.failed" in broken.text
        last = (await classroom.get(url + "/runs")).json()[0]
        assert last["node"] == "rethink" and last["resumable"]
        resumed = await classroom.post(url + "/runs/" + last["id"] + "/resume")
        assert "turn.completed" in resumed.text and "Counterexample." in resumed.text, resumed.text
        assert speakers == ["Analytical classmate", "Skeptical classmate", "Skeptical classmate"]
        assert (await classroom.get(url)).json()["progress"][slide]["draft"] == "preserve concurrent edit"
        assert (await classroom.get(url + "/runs")).json()[0]["usage"]["steps"] == 10  # two checkpointed decisions and executions
        monkeypatch.setattr("services.agent_service.app.classroom.complete", teaching_fixture)

        # A crashed worker must not leave the classroom blocked by a stale turn.
        from datetime import UTC, datetime, timedelta
        from services.harness_runtime.app.models import AgentRun
        from services.harness_runtime.app.runtime import interrupt_expired
        from services.course_service.app.models.trace import Trace

        runs = (await classroom.get(url + "/runs")).json()
        past = UUID(runs[-1]["id"])
        async with AsyncSessionLocal.begin() as db:
            old = await db.get(AgentRun, past)
            old.status, old.lease = "running", uuid4()
            old.lease_until = datetime.now(UTC) - timedelta(minutes=1)
            (await db.get(Trace, past)).status = "running"
        await interrupt_expired()
        stale_run = (await classroom.get(url + "/runs")).json()[-1]
        assert stale_run["status"] == "interrupted" and not stale_run["resumable"]
        async with AsyncSessionLocal() as db:
            assert (await db.get(Trace, past)).status == "interrupted"

        # Only the newest preference for this learner survives, including during a vector outage.
        from services.learner_service.app import memory
        from unittest.mock import AsyncMock
        async with AsyncSessionLocal.begin() as db:
            await memory.remember(db, owner, course, UUID(slide), "Tests", "preference",
                                  "method", "old", "inferred", "method")
            await memory.remember(db, owner, course, UUID(slide), "Tests", "preference",
                                  "method", "latest", "inferred", "method")
        with monkeypatch.context() as outage:
            provider = SimpleNamespace(name="offline", model="test", embed=AsyncMock(side_effect=TimeoutError()))
            outage.setattr(memory, "get_embedding_provider", lambda: provider)
            assert await memory.recall(uuid4(), "Tests") == []
            assert not provider.embed.await_count
            matches = await memory.recall(owner, "Tests")
            assert [(m["note"], m["similarity"]) for m in matches] == [("latest", None)]

        # One form submit produces one trace with one observation per question.
        from sqlalchemy import select
        from services.course_service.app.models.course import Scene, ScenePayload
        from eval.orchestration.teaching_evidence import evaluate
        from services.harness_runtime.app.evaluation import suggestions
        from services.learner_service.app.study import learning_comparison
        from services.learner_service.app.models import LearningEvent

        quiz_id=uuid4()
        async with AsyncSessionLocal.begin() as db:
            chapter=(await db.get(Scene, slide)).chapter_id
            db.add(Scene(id=quiz_id,version_id=version,chapter_id=chapter,scene_type="quiz",
                         title="Two checks",order_no=3,content_locale="en"))
            await db.flush()
            db.add(ScenePayload(scene_id=quiz_id,payload_json={"questions":[
                {"id":key,"type":"single_choice","stem":key,"options":["A","B"],"answer":"A"}
                for key in ("q1","q2")]}))
        before = (await classroom.get(url)).json()
        outline = (await classroom.get(url, params={"outline": True})).json()
        assert len(outline) == before["scene_count"]
        assert outline[before["scene_index"]]["id"] == before["scene"]["id"]
        assert next(s for s in outline if s["id"] == str(copied))["payload"]["elements"]
        assert next(s for s in outline if s["id"] == str(quiz_id)) == {
            "id": str(quiz_id), "type": "quiz", "title": "Two checks", "summary": "q1",
        }
        assert (await classroom.get(url)).json()["last_seq"] == before["last_seq"]
        move = await classroom.post(url+"/navigation",json={"direction":"scene","scene":str(quiz_id)})
        assert move.is_success,move.text
        path = url+"/quizzes/"+str(quiz_id)
        initial = (await classroom.get(path)).json()
        body = {"attempt_id":initial["attemptId"],"phase":"submitted","answers":{"q1":"1","q2":"0"},"locale":"en"}
        invalid = {**body, "answers": {"q1": "10", "q2": "0"}}
        assert (await classroom.post(path, json=invalid)).status_code == 422
        submitted = await classroom.post(path,json=body)
        assert submitted.is_success,submitted.text
        assert [r["correct"] for r in submitted.json()["state"]["results"]]==[False, True]
        assert (await classroom.post(path,json=body)).json()==submitted.json()
        async with AsyncSessionLocal() as db:
            rows = list(await db.scalars(select(LearningEvent).where(LearningEvent.scene_id==quiz_id)))
            assert len(rows)==2 and rows[0].trace_id==rows[1].trace_id
            assert {r.detail["question_id"]:r.score for r in rows}=={"q1":0,"q2":1}
            assert await learning_comparison(db, rows[0].student_id) == []
            report = await evaluate(rows[0].session_id)
            assert sum(report["observations"].values()) == 1
            tips = await suggestions(db, course)
            assert [(t["samples"], t["average_score"]) for t in tips] == [(2, .5)]
            for row in rows:
                row.detail = {**row.detail, "origin": "scripted"}
            await db.flush()
            assert await suggestions(db, course) == []
        summary = (await classroom.get(url+"/summary")).json()
        assert (summary["attempts"],summary["passed"])==(2,1)
