from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import filter_stmt_by_projects, get_allowed_project_ids
from app.auth import get_current_user
from app.db import get_db
from app.models import BrmsSample, DcslimsSequencingRun, Project, User, ZblimsExtraction
from app.services.hub_geo import aggregate_brms_host_geo, aggregate_sample_kind
from app.services.hub_dcs_volume import compute_dcs_data_volume
from app.services.dcs_delivery_time import count_dcs_delivery_time_coverage
from app.services.hub_sequencing import compute_sequencing_progress
from app.services.project_service import period_bounds
from app.services.hub_lookup import hub_lookup, hub_search_suggestions
from app.services.hub_species_class import aggregate_brms_by_class
from app.services.hub_stats_counts import (
    _count_brms_in_range,
    apply_brms_stats_scope,
    collect_stats_years,
    count_dcs_production_samples,
    count_zblims_derivatives,
    hub_stats_meta,
)
from app.services.submitted_at_util import stats_time_column

router = APIRouter(prefix="/api/hub", tags=["hub"])


def _fmt_dt(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def _project_brief(p: Project | None) -> dict | None:
    if not p:
        return None
    return {"id": p.id, "name": p.name, "color": p.color}


def _is_all_years(year: str | int | None) -> bool:
    if year is None:
        return True
    s = str(year).strip().lower()
    return s in ("", "all", "不限", "*", "none", "null")


def _parse_year_int(year: str | int | None) -> int:
    if isinstance(year, int):
        return year
    return int(str(year).strip())


@router.get("/sample-names")
async def search_sample_names(
    q: str = "",
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    """兼容旧前端：返回字符串列表。"""
    items = await hub_search_suggestions(db, q, limit, allowed_ids)
    return [x["value"] for x in items]


@router.get("/search")
async def hub_search(
    q: str = "",
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return {"items": await hub_search_suggestions(db, q, limit, allowed_ids)}


@router.get("/samples/lookup")
async def hub_lookup_api(
    q: str,
    module: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return await hub_lookup(db, q, allowed_ids, module_hint=module)


@router.get("/samples/by-name/{sample_name}")
async def hub_by_sample_name(
    sample_name: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return await hub_lookup(db, sample_name, allowed_ids)


def _count_stmt(model, project_id: str | None, start: datetime | None, end: datetime | None):
    stmt = select(func.count()).select_from(model)
    if start is not None and end is not None:
        tcol = stats_time_column(model.submitted_at, model.entered_at)
        stmt = stmt.where(tcol >= start, tcol < end)
    if project_id:
        stmt = stmt.where(model.project_id == project_id)
    if model is BrmsSample:
        stmt = apply_brms_stats_scope(stmt)
    return stmt


def _pct(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(part / total * 100, 1)


async def _module_project_timeline(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None,
    timeline_spec: list[tuple[str, datetime, datetime]],
    module: str,
) -> list[dict]:
    """按时间桶 + 归属项目拆分单模块数据量（用于占比图）。"""
    projects_r = await db.execute(select(Project).order_by(Project.name))
    projects = [
        p
        for p in projects_r.scalars().all()
        if (not project_id or p.id == project_id)
        and (allowed_ids is None or p.id in allowed_ids)
    ]
    rows: list[dict] = []
    for label, d0, d1 in timeline_spec:
        segments: list[dict] = []
        for proj in projects:
            if module == "brms":
                stmt = _count_stmt(BrmsSample, proj.id, d0, d1)
                stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
                val = (await db.execute(stmt)).scalar() or 0
            elif module == "zblims":
                val = await count_zblims_derivatives(db, allowed_ids, proj.id, d0, d1)
            else:
                val = await count_dcs_production_samples(db, allowed_ids, proj.id, d0, d1)
            if val > 0:
                segments.append(
                    {"project_id": proj.id, "name": proj.name, "value": val, "color": proj.color}
                )
        rows.append({"label": label, "segments": segments, "total": sum(s["value"] for s in segments)})
    return rows


async def _hub_analytics_data(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
    period: str = "year",
    year: str | int | None = "all",
    month: int | None = None,
) -> dict:
    if project_id and allowed_ids is not None and project_id not in allowed_ids:
        raise HTTPException(403, "无权查看该项目统计")
    now = datetime.utcnow()
    all_years = _is_all_years(year)
    if all_years:
        start, end = None, None
        y, m = now.year, now.month
        range_label = "全部年份"
    else:
        y = _parse_year_int(year)
        m = month or now.month
        start, end = period_bounds(
            period if period in ("year", "month") else "year", y, m if period == "month" else None
        )
        range_label = f"{y}年{m}月" if period == "month" else f"{y}年"

    def _scoped_count(model, pid: str | None, t_start: datetime | None, t_end: datetime | None):
        stmt = _count_stmt(model, pid, t_start, t_end)
        stmt = filter_stmt_by_projects(stmt, model, allowed_ids)
        return stmt

    brms_n = (await db.execute(_scoped_count(BrmsSample, project_id, start, end))).scalar() or 0
    zbl_n = await count_zblims_derivatives(db, allowed_ids, project_id, start, end)
    dcs_n = await count_dcs_production_samples(db, allowed_ids, project_id, start, end)

    by_project: list[dict] = []
    projects_r = await db.execute(select(Project).order_by(Project.name))
    for proj in projects_r.scalars().all():
        if project_id and proj.id != project_id:
            continue
        if allowed_ids is not None and proj.id not in allowed_ids:
            continue
        b_stmt = _count_stmt(BrmsSample, proj.id, start, end)
        b_stmt = filter_stmt_by_projects(b_stmt, BrmsSample, allowed_ids)
        b = (await db.execute(b_stmt)).scalar() or 0
        z = await count_zblims_derivatives(db, allowed_ids, proj.id, start, end)
        d = await count_dcs_production_samples(db, allowed_ids, proj.id, start, end)
        total = b + z + d
        if total > 0:
            by_project.append(
                {
                    "project_id": proj.id,
                    "project_name": proj.name,
                    "color": proj.color,
                    "brms": b,
                    "zblims": z,
                    "dcslims": d,
                    "total": total,
                }
            )

    timeline: list[dict] = []
    if all_years:
        years_list = await collect_stats_years(db, allowed_ids, project_id)
        for yr in sorted(years_list):
            d0 = datetime(yr, 1, 1)
            d1 = datetime(yr + 1, 1, 1)
            timeline.append(
                {
                    "label": str(yr),
                    "brms": (await db.execute(_scoped_count(BrmsSample, project_id, d0, d1))).scalar() or 0,
                    "zblims": await count_zblims_derivatives(db, allowed_ids, project_id, d0, d1),
                    "dcslims": await count_dcs_production_samples(db, allowed_ids, project_id, d0, d1),
                }
            )
    elif period == "month":
        from calendar import monthrange

        days = monthrange(y, m)[1]
        for day in range(1, days + 1):
            d0 = datetime(y, m, day)
            d1 = datetime(y, m, day + 1) if day < days else end
            timeline.append(
                {
                    "label": f"{m}/{day}",
                    "brms": (await db.execute(_scoped_count(BrmsSample, project_id, d0, d1))).scalar() or 0,
                    "zblims": await count_zblims_derivatives(db, allowed_ids, project_id, d0, d1),
                    "dcslims": await count_dcs_production_samples(db, allowed_ids, project_id, d0, d1),
                }
            )
    else:
        for mo in range(1, 13):
            d0 = datetime(y, mo, 1)
            d1 = datetime(y, mo + 1, 1) if mo < 12 else end
            if d0 >= end:
                break
            timeline.append(
                {
                    "label": f"{y}-{mo:02d}",
                    "brms": (await db.execute(_scoped_count(BrmsSample, project_id, d0, d1))).scalar() or 0,
                    "zblims": await count_zblims_derivatives(db, allowed_ids, project_id, d0, d1),
                    "dcslims": await count_dcs_production_samples(db, allowed_ids, project_id, d0, d1),
                }
            )

    brms_stmt = select(BrmsSample.host_species, BrmsSample.region)
    if start is not None and end is not None:
        brms_t = stats_time_column(BrmsSample.submitted_at, BrmsSample.entered_at)
        brms_stmt = brms_stmt.where(brms_t >= start, brms_t < end)
    if project_id:
        brms_stmt = brms_stmt.where(BrmsSample.project_id == project_id)
    brms_stmt = apply_brms_stats_scope(brms_stmt)
    brms_stmt = filter_stmt_by_projects(brms_stmt, BrmsSample, allowed_ids)
    brms_rows = (await db.execute(brms_stmt)).all()
    by_host, by_province = aggregate_brms_host_geo(brms_rows)

    kind_stmt = select(BrmsSample.sample_kind)
    if start is not None and end is not None:
        brms_t = stats_time_column(BrmsSample.submitted_at, BrmsSample.entered_at)
        kind_stmt = kind_stmt.where(brms_t >= start, brms_t < end)
    if project_id:
        kind_stmt = kind_stmt.where(BrmsSample.project_id == project_id)
    kind_stmt = apply_brms_stats_scope(kind_stmt)
    kind_stmt = filter_stmt_by_projects(kind_stmt, BrmsSample, allowed_ids)
    by_sample_kind = aggregate_sample_kind((await db.execute(kind_stmt)).all())

    by_class = await aggregate_brms_by_class(db, allowed_ids, project_id, start, end)

    module_share_timeline = []
    for t in timeline:
        total = t["brms"] + t["zblims"] + t["dcslims"]
        module_share_timeline.append(
            {
                **t,
                "total": total,
                "brms_pct": _pct(t["brms"], total),
                "zblims_pct": _pct(t["zblims"], total),
                "dcslims_pct": _pct(t["dcslims"], total),
            }
        )

    timeline_spec: list[tuple[str, datetime, datetime]] = []
    if all_years:
        years_list = await collect_stats_years(db, allowed_ids, project_id)
        for yr in sorted(years_list):
            timeline_spec.append((str(yr), datetime(yr, 1, 1), datetime(yr + 1, 1, 1)))
    elif period == "month":
        from calendar import monthrange

        days = monthrange(y, m)[1]
        for day in range(1, days + 1):
            d0 = datetime(y, m, day)
            d1 = datetime(y, m, day + 1) if day < days else end
            timeline_spec.append((f"{m}/{day}", d0, d1))
    else:
        for mo in range(1, 13):
            d0 = datetime(y, mo, 1)
            d1 = datetime(y, mo + 1, 1) if mo < 12 else end
            if d0 >= end:
                break
            timeline_spec.append((f"{y}-{mo:02d}", d0, d1))

    module_project_timeline = {
        mod: await _module_project_timeline(db, allowed_ids, project_id, timeline_spec, mod)
        for mod in ("brms", "zblims", "dcslims")
    }

    sequencing_progress = await compute_sequencing_progress(
        db, allowed_ids, project_id, start, end
    )

    stats_meta = await hub_stats_meta(db, allowed_ids, project_id)
    rec_year = stats_meta["recommended_year"]
    year_hint = None
    if not all_years and period == "year" and brms_n == 0 and y != rec_year:
        rec_brms = await _count_brms_in_range(
            db,
            allowed_ids,
            project_id,
            datetime(rec_year, 1, 1),
            datetime(rec_year + 1, 1, 1),
        )
        if rec_brms > 0:
            year_hint = (
                f"当前 {y} 年筛选下无 BRMS 送样记录，"
                f"库内数据主要在 {rec_year} 年，可切换为「不限年份」或选择 {rec_year} 年。"
            )

    return {
        "period": period,
        "year": None if all_years else y,
        "all_years": all_years,
        "month": m if period == "month" and not all_years else None,
        "range_start": start.isoformat() if start else None,
        "range_end": end.isoformat() if end else None,
        "range_label": range_label,
        "stats_by": "submitted_at",
        "stats_time_basis": {
            "brms": "送样时间",
            "zblims": "送样时间",
            "dcslims": "交付时间（缺失回退上传时间）",
        },
        "available_years": stats_meta["years"],
        "recommended_year": rec_year,
        "year_hint": year_hint,
        "count_basis": {
            "brms": "sample_name",
            "zblims": "derivative_code",
            "dcslims": "production_sample_id",
        },
        "totals": {"brms": brms_n, "zblims": zbl_n, "dcslims": dcs_n},
        "by_project": by_project,
        "timeline": timeline,
        "by_host": by_host,
        "by_province": by_province,
        "by_sample_kind": by_sample_kind,
        "by_class": by_class,
        "module_share_timeline": module_share_timeline,
        "module_project_timeline": module_project_timeline,
        "sequencing_progress": sequencing_progress,
    }


@router.get("/analytics")
async def hub_analytics(
    project_id: str | None = None,
    period: str = "year",
    year: str = Query("all", description="统计年份，all 表示不限年份"),
    month: int | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return await _hub_analytics_data(db, allowed_ids, project_id, period, year, month)


@router.get("/stats-meta")
async def hub_stats_meta_api(
    project_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    if project_id and allowed_ids is not None and project_id not in allowed_ids:
        raise HTTPException(403, "无权查看该项目统计")
    return await hub_stats_meta(db, allowed_ids, project_id)


@router.get("/stats")
async def hub_stats(
    project_id: str | None = None,
    period: str = "year",
    year: str = Query("all", description="统计年份，all 表示不限年份"),
    month: int | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    """顶部统计卡片：与 /analytics 使用相同的项目与送样时间筛选。"""
    if project_id and allowed_ids is not None and project_id not in allowed_ids:
        raise HTTPException(403, "无权查看该项目统计")

    now = datetime.utcnow()
    all_years = _is_all_years(year)
    if all_years:
        start, end = None, None
        range_label = "全部年份"
    else:
        y = _parse_year_int(year)
        m = month or now.month
        start, end = period_bounds(
            period if period in ("year", "month") else "year",
            y,
            m if period == "month" else None,
        )
        range_label = f"{y}年{m}月" if period == "month" else f"{y}年"

    def _count(model, link_pending: bool = False):
        stmt = select(func.count()).select_from(model)
        if project_id:
            stmt = stmt.where(model.project_id == project_id)
        if start is not None and end is not None:
            tcol = stats_time_column(model.submitted_at, model.entered_at)
            stmt = stmt.where(tcol >= start, tcol < end)
        if model is BrmsSample:
            stmt = apply_brms_stats_scope(stmt)
        stmt = filter_stmt_by_projects(stmt, model, allowed_ids)
        if link_pending:
            stmt = stmt.where(model.link_status == "pending")
        return stmt

    brms = (await db.execute(_count(BrmsSample))).scalar() or 0
    zbl = await count_zblims_derivatives(db, allowed_ids, project_id, start, end)
    dcs = await count_dcs_production_samples(db, allowed_ids, project_id, start, end)
    pending_z = (await db.execute(_count(ZblimsExtraction, link_pending=True))).scalar() or 0
    pending_d = (await db.execute(_count(DcslimsSequencingRun, link_pending=True))).scalar() or 0
    dcs_data_volume = await compute_dcs_data_volume(db, allowed_ids, project_id, start, end)
    dcs_delivery_coverage = await count_dcs_delivery_time_coverage(db, allowed_ids, project_id)
    return {
        "brms_samples": brms,
        "zblims_extractions": zbl,
        "dcslims_runs": dcs,
        "pending_zblims_links": pending_z,
        "pending_dcslims_links": pending_d,
        "dcs_data_volume": dcs_data_volume,
        "dcs_delivery_time": dcs_delivery_coverage,
        "range_label": range_label,
        "period": period,
        "year": None if all_years else _parse_year_int(year),
        "all_years": all_years,
        "month": (month or now.month) if period == "month" and not all_years else None,
        "project_id": project_id,
        "filtered": (not all_years) or bool(project_id),
        "count_basis": {
            "zblims": "derivative_code",
            "dcslims": "production_sample_id",
        },
        "stats_time_basis": {
            "brms": "送样时间",
            "zblims": "送样时间",
            "dcslims": "交付时间（缺失回退上传时间）",
        },
    }
