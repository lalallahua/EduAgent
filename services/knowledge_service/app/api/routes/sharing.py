from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from services.course_service.app.api.routes.content import current_user_id
from services.course_service.app.db.session import get_db
from services.course_service.app.models.course import User
from services.knowledge_service.app.models.knowledge import Asset, Material, MaterialGrant
from services.knowledge_service.app.services.access import readable_material
from services.knowledge_service.app.services.storage import object_storage

router = APIRouter(prefix="/materials")


async def owned_material(db, material_id, actor):
    material = await db.scalar(select(Material).where(Material.id == material_id, Material.owner_id == actor))
    if material is None:
        raise HTTPException(404, "Material not found")
    return material


class ShareSettings(BaseModel):
    public: bool


class Recipient(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.get("/{material_id}/sharing")
async def sharing(material_id: UUID, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    material = await owned_material(db, material_id, actor)
    guests = await db.execute(select(User.id, User.email).join(MaterialGrant, MaterialGrant.user_id == User.id)
                              .where(MaterialGrant.material_id == material_id).order_by(User.email))
    return {"public": material.publicly_shared, "recipients": [{"id": row.id, "email": row.email} for row in guests]}


@router.put("/{material_id}/sharing")
async def set_sharing(material_id: UUID, payload: ShareSettings, actor: UUID = Depends(current_user_id),
                      db: AsyncSession = Depends(get_db)):
    material = await owned_material(db, material_id, actor)
    material.publicly_shared = payload.public
    await db.commit()
    return {"public": material.publicly_shared}


@router.post("/{material_id}/sharing")
async def grant(material_id: UUID, payload: Recipient, actor: UUID = Depends(current_user_id),
                db: AsyncSession = Depends(get_db)):
    await owned_material(db, material_id, actor)
    guest = await db.scalar(select(User).where(User.email == payload.email.strip().lower(), User.status == "active"))
    if guest is None or guest.id == actor:
        raise HTTPException(404, "Recipient account not found")
    await db.execute(insert(MaterialGrant).values(material_id=material_id, user_id=guest.id).on_conflict_do_nothing())
    await db.commit()
    return {"id": guest.id, "email": guest.email}


@router.delete("/{material_id}/sharing/{recipient}", status_code=204)
async def revoke(material_id: UUID, recipient: UUID, actor: UUID = Depends(current_user_id),
                 db: AsyncSession = Depends(get_db)):
    await owned_material(db, material_id, actor)
    await db.execute(delete(MaterialGrant).where(MaterialGrant.material_id == material_id, MaterialGrant.user_id == recipient))
    await db.commit()


@router.get("/{material_id}/file")
async def download(material_id: UUID, actor: UUID = Depends(current_user_id), db: AsyncSession = Depends(get_db)):
    from urllib.parse import quote

    asset = await db.scalar(select(Asset).join(Material, Material.asset_id == Asset.id)
                            .where(Material.id == material_id, readable_material(actor)))
    if asset is None:
        raise HTTPException(404, "Material not found")
    return Response(await object_storage.get_bytes(key=asset.storage_key), media_type=asset.mime_type,
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(asset.original_filename),
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
