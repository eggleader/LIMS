"""物种 → 纲 对照表 API（供首页按纲统计）。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_system_manager
from app.db import get_db
from app.models import SpeciesClassMapping, User
from app.services.species_class_seed import seed_species_class_from_brms

router = APIRouter(prefix="/api/species-class", tags=["species-class"])


class SpeciesClassBody(BaseModel):
    host_species: str = Field(..., min_length=1, max_length=100)
    taxonomic_class: str = Field(..., min_length=1, max_length=64)
    notes: str | None = None


@router.get("")
async def list_mappings(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_system_manager),
):
    r = await db.execute(select(SpeciesClassMapping).order_by(SpeciesClassMapping.host_species))
    items = [
        {
            "id": x.id,
            "host_species": x.host_species,
            "taxonomic_class": x.taxonomic_class,
            "notes": x.notes,
        }
        for x in r.scalars().all()
    ]
    return {"items": items, "total": len(items)}


@router.post("")
async def upsert_mapping(
    body: SpeciesClassBody,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_system_manager),
):
    host = body.host_species.strip()
    r = await db.execute(select(SpeciesClassMapping).where(SpeciesClassMapping.host_species == host))
    row = r.scalar_one_or_none()
    if row:
        row.taxonomic_class = body.taxonomic_class.strip()
        row.notes = body.notes
    else:
        row = SpeciesClassMapping(
            id=str(uuid.uuid4()),
            host_species=host,
            taxonomic_class=body.taxonomic_class.strip(),
            notes=body.notes,
        )
        db.add(row)
    await db.commit()
    return {"id": row.id, "host_species": row.host_species, "taxonomic_class": row.taxonomic_class}


@router.post("/auto-seed")
async def auto_seed_mappings(
    overwrite: bool = False,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_system_manager),
):
    result = await seed_species_class_from_brms(db, overwrite=overwrite)
    await db.commit()
    return result


@router.delete("/{mapping_id}")
async def delete_mapping(
    mapping_id: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_system_manager),
):
    r = await db.execute(select(SpeciesClassMapping).where(SpeciesClassMapping.id == mapping_id))
    row = r.scalar_one_or_none()
    if not row:
        raise HTTPException(404, "记录不存在")
    await db.delete(row)
    await db.commit()
    return {"ok": True}
