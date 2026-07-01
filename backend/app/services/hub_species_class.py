"""BRMS 样本按物种纲（taxonomic class）聚合统计。"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import filter_stmt_by_projects
from app.services.species_class_infer import infer_taxonomic_class
from app.models import BrmsSample, SpeciesClassMapping
from app.services.hub_stats_counts import apply_brms_stats_scope
from app.services.submitted_at_util import stats_time_column


async def aggregate_brms_by_class(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
    start=None,
    end=None,
) -> list[dict]:
    stmt = select(BrmsSample.host_species)
    if start is not None and end is not None:
        tcol = stats_time_column(BrmsSample.submitted_at, BrmsSample.entered_at)
        stmt = stmt.where(tcol >= start, tcol < end)
    if project_id:
        stmt = stmt.where(BrmsSample.project_id == project_id)
    stmt = apply_brms_stats_scope(stmt)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    host_rows = (await db.execute(stmt)).all()

    mapping_r = await db.execute(select(SpeciesClassMapping.host_species, SpeciesClassMapping.taxonomic_class))
    class_by_host = {str(h).strip(): c for h, c in mapping_r.all() if h}

    counter: Counter[str] = Counter()
    for (host,) in host_rows:
        key = str(host or "").strip() or "未知物种"
        tax_class = class_by_host.get(key) or infer_taxonomic_class(key)
        counter[tax_class] += 1

    return [{"name": name, "count": count} for name, count in counter.most_common()]
