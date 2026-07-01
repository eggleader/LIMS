"""枢纽统计口径：ZBLIMS 按衍生物编号去重，DCSLIMS 按生产样品编号去重。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import filter_stmt_by_projects
from app.models import BrmsSample, DcslimsSequencingRun, ZblimsExtraction
from app.services.project_service import period_bounds
from app.services.dcs_record_sync import DCS_DELIVERY_TERMINATED
from app.services.submitted_at_util import sql_year_label, stats_time_column

_STATS_MODELS = (BrmsSample, ZblimsExtraction, DcslimsSequencingRun)


def apply_brms_stats_scope(stmt):
    """混样池等标记为 exclude_from_stats 的 BRMS 记录不计入统计。"""
    return stmt.where(BrmsSample.exclude_from_stats.is_(False))


def _time_filter(model, start: datetime | None, end: datetime | None):
    if start is None or end is None:
        return None
    tcol = stats_time_column(model.submitted_at, model.entered_at)
    return (tcol >= start, tcol < end)


async def count_zblims_derivatives(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> int:
    """核酸提取份数 = 不重复衍生物编号数量。"""
    stmt = (
        select(func.count(func.distinct(ZblimsExtraction.derivative_code)))
        .select_from(ZblimsExtraction)
        .where(
            ZblimsExtraction.derivative_code.isnot(None),
            ZblimsExtraction.derivative_code != "",
        )
    )
    if project_id:
        stmt = stmt.where(ZblimsExtraction.project_id == project_id)
    tf = _time_filter(ZblimsExtraction, start, end)
    if tf:
        stmt = stmt.where(*tf)
    stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
    return (await db.execute(stmt)).scalar() or 0


async def count_dcs_production_samples(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> int:
    """测序样品数 = 不重复生产样品编号数量（交付状态「终止」视为测序失败，不计入）。"""
    stmt = (
        select(func.count(func.distinct(DcslimsSequencingRun.production_sample_id)))
        .select_from(DcslimsSequencingRun)
        .where(
            DcslimsSequencingRun.production_sample_id.isnot(None),
            DcslimsSequencingRun.production_sample_id != "",
            DcslimsSequencingRun.delivery_status != DCS_DELIVERY_TERMINATED,
        )
    )
    if project_id:
        stmt = stmt.where(DcslimsSequencingRun.project_id == project_id)
    tf = _time_filter(DcslimsSequencingRun, start, end)
    if tf:
        stmt = stmt.where(*tf)
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    return (await db.execute(stmt)).scalar() or 0


async def _count_brms_in_range(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None,
    start: datetime | None,
    end: datetime | None,
) -> int:
    stmt = select(func.count()).select_from(BrmsSample)
    tf = _time_filter(BrmsSample, start, end)
    if tf:
        stmt = stmt.where(*tf)
    if project_id:
        stmt = stmt.where(BrmsSample.project_id == project_id)
    stmt = apply_brms_stats_scope(stmt)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    return (await db.execute(stmt)).scalar() or 0


async def collect_stats_years(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
) -> list[int]:
    """库内有送样/录入时间的年份（降序）。"""
    years: set[int] = {datetime.utcnow().year}
    dialect = db.get_bind().dialect.name
    for model in _STATS_MODELS:
        tcol = stats_time_column(model.submitted_at, model.entered_at)
        stmt = select(func.distinct(sql_year_label(tcol, dialect))).select_from(model)
        if project_id:
            stmt = stmt.where(model.project_id == project_id)
        stmt = filter_stmt_by_projects(stmt, model, allowed_ids)
        for (ystr,) in (await db.execute(stmt)).all():
            if ystr and str(ystr).isdigit():
                years.add(int(ystr))
    return sorted(years, reverse=True)


async def recommended_stats_year(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
) -> int:
    """推荐默认统计年：该年三模块合计条数最多（BRMS 优先）。"""
    years = await collect_stats_years(db, allowed_ids, project_id)
    if not years:
        return datetime.utcnow().year
    best_y = years[0]
    best_score = -1
    for y in years:
        start, end = period_bounds("year", y)
        brms_n = await _count_brms_in_range(db, allowed_ids, project_id, start, end)
        zbl_n = await count_zblims_derivatives(db, allowed_ids, project_id, start, end)
        dcs_n = await count_dcs_production_samples(db, allowed_ids, project_id, start, end)
        score = brms_n * 1000 + zbl_n + dcs_n
        if score > best_score:
            best_score = score
            best_y = y
    return best_y


async def hub_stats_meta(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
) -> dict:
    years = await collect_stats_years(db, allowed_ids, project_id)
    rec = await recommended_stats_year(db, allowed_ids, project_id)
    return {"years": years, "recommended_year": rec}
