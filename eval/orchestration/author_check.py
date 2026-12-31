"""Real model and version acceptance for a dedicated live database only."""
import asyncio
import json
from pathlib import Path
from uuid import UUID,uuid4

from services.course_service.app.api.routes.revisions import publish
from services.course_service.app.db.session import AsyncSessionLocal,engine
from services.course_service.app.services.course_document import assemble_course_document
from services.generation_service.app.main import author, copy_content, save_document
from services.generation_service.app.author import Command


async def run(version,actor,folder,curve=False):
    if not engine.url.database.startswith("edu_live_"):
        raise RuntimeError("Requires dedicated verification database")
    from services.course_service.app.models.course import CourseVersion
    async with AsyncSessionLocal() as db:
        source = await db.get(CourseVersion,version)
        doc = await assemble_course_document(db,course_id=source.course_id,version_id=version,owner_id=actor)
    course = uuid4()
    draft = copy_content(doc,course)
    await save_document(draft,actor,new_course=True)
    async def apply(before, index, instruction):
        async with AsyncSessionLocal() as db:
            result=await author(course,before.course_metadata.version_id,
               Command(scene_id=before.scenes[index].id,base_revision=1,instruction=instruction,undo=not instruction),actor,db)
            print(result["operation"],flush=True)
            after=await assemble_course_document(db,course_id=course,version_id=UUID(result["version_id"]),owner_id=actor)
            return after

    if curve:
        edited=await apply(draft,0,"在本页后插入欧姆定律交互实验，用 ohm 模式，电流 1、2、3、4、5、6，初始电阻 2 欧姆。")
        assert edited.scenes[1].payload.state_contract["mode"]=="ohm"
    else:
        changed=await apply(draft,0,"在本页之后插入累加器交互实验，使用 7、3、12、9、4、18、6、14 这些整数。")
        assert len(changed.scenes)==len(draft.scenes)+1 and changed.scenes[1].type=="interactive"
        rewritten=await apply(changed,1,"请把当前实验替换为一页对比数组长度与元素总和的幻灯片，附上简短讲稿。")
        assert rewritten.scenes[1].type=="slide" and len(rewritten.scenes)==len(changed.scenes)
        deleted=await apply(rewritten,1,"删除选中的这一页")
        assert len(deleted.scenes)==len(draft.scenes)
        assert (await apply(deleted,0,"")).scenes==rewritten.scenes
        assert (await apply(rewritten,1,"")).scenes==changed.scenes
        restored=await apply(changed,1,"")
        assert draft.scenes==restored.scenes
        edited=await apply(restored,0,"在本页之后插入一个数组求和的交互实验，使用 7、3、12、9、4、18、6、14。")
    assert edited.scenes[1].type=="interactive"
    async with AsyncSessionLocal() as db:
        result=await publish(course,edited.course_metadata.version_id,actor,db)
    folder.mkdir(parents=True,exist_ok=True)
    report={"origin":"scripted","before":len(draft.scenes),"after":len(edited.scenes),"undo":not curve,"replaced":not curve,"deleted":not curve,
            "version":str(result["version_id"]),"lab":str(edited.scenes[1].id),
            "mode":edited.scenes[1].payload.state_contract["mode"],
            "project":str(next(s.id for s in edited.scenes if s.type=="pbl"))}
    (folder/"author.json").write_text(json.dumps(report,indent=2))


if __name__=="__main__":
    import sys
    asyncio.run(run(UUID(sys.argv[1]),UUID(sys.argv[2]),Path(sys.argv[3]),"--curve" in sys.argv[4:]))
