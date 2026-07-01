"""从库内物种自动补全 species_class_mappings。"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrmsSample, SpeciesClassMapping
from app.services.species_class_infer import infer_taxonomic_class


async def seed_species_class_from_brms(db: AsyncSession, overwrite: bool = False) -> dict:
    """为库内 host_species 写入推测纲；已有映射默认保留（overwrite=True 时覆盖）。"""
    existing_r = await db.execute(select(SpeciesClassMapping))
    existing = {m.host_species: m for m in existing_r.scalars().all()}

    hosts_r = await db.execute(
        select(BrmsSample.host_species)
        .where(BrmsSample.host_species.isnot(None), BrmsSample.host_species != "")
        .distinct()
    )
    hosts = [str(h).strip() for (h,) in hosts_r.all() if h and str(h).strip()]

    created = updated = skipped = 0
    for host in hosts:
        inferred = infer_taxonomic_class(host)
        row = existing.get(host)
        if row:
            if overwrite and row.taxonomic_class != inferred:
                row.taxonomic_class = inferred
                updated += 1
            else:
                skipped += 1
            continue
        db.add(
            SpeciesClassMapping(
                id=str(uuid.uuid4()),
                host_species=host,
                taxonomic_class=inferred,
                notes="系统自动推测",
            )
        )
        created += 1

    await db.flush()
    return {"created": created, "updated": updated, "skipped": skipped, "total_hosts": len(hosts)}
