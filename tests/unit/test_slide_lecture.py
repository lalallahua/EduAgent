from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from services.agent_service.app.models import SlideLecture
from services.course_service.app.models.course import Scene, ScenePayload
from services.media_service.app.lectures import slide_lecture


async def test_short_script_takes_precedence_over_expanded_lecture():
    scene = Scene(id=uuid4(), version_id=uuid4(), title="RGB", scene_type="slide",
                  revision=2, content_locale="zh-CN")
    payload = ScenePayload(payload_json={"narration": "保持红色和蓝色。\n\n绿色从 255 降至 165。"})
    session = SimpleNamespace(course_version_id=scene.version_id)
    db = AsyncMock()
    db.execute.return_value = Mock()
    db.execute.return_value.one_or_none.return_value = (scene, payload)
    db.get.return_value = SlideLecture(paragraphs=["旧的扩写稿"], detailed=True)

    _, notes, edition = await slide_lecture(db, session, scene.id, "zh-CN", uuid4())
    assert notes == ["保持红色和蓝色。", "绿色从 255 降至 165。"]
    assert edition == "narration"
    db.get.assert_not_awaited()

    payload.payload_json["narration"] = None
    _, notes, edition = await slide_lecture(db, session, scene.id, "zh-CN", uuid4())
    assert notes == ["旧的扩写稿"]
    assert edition == "detailed"
    db.get.assert_awaited_once_with(SlideLecture, (scene.id, 2, "zh-CN"))
