from sqlalchemy import or_, select

from services.knowledge_service.app.models.knowledge import Material, MaterialGrant


def readable_material(actor_id):
    grant = select(MaterialGrant.material_id).where(
        MaterialGrant.material_id == Material.id, MaterialGrant.user_id == actor_id,
    ).exists()
    return or_(Material.owner_id == actor_id, Material.publicly_shared.is_(True), grant)
