"""DCSLIMS 交付时间：入库、回填与缺失统计。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import filter_stmt_by_projects
from app.models import DcslimsSequencingRun
from app.services.submitted_at_util import extract_dcs_delivery_at, resolve_dcs_submitted_at


async def backfill_dcs_submitted_from_delivery(db: AsyncSession) -> dict:
    """
    将已入库 DCS 的 submitted_at 改为优先取 raw「交付时间」，
    无法解析时回退 entered_at（上传时间）。可重复执行（幂等）。
    """
    rows = (await db.execute(select(DcslimsSequencingRun))).scalars().all()
    updated = 0
    from_delivery = 0
    from_upload = 0
    for run in rows:
        raw = run.raw if isinstance(run.raw, dict) else {}
        entered = run.entered_at or datetime.utcnow()
        new_sub, used_delivery = resolve_dcs_submitted_at(raw, entered)
        if used_delivery:
            from_delivery += 1
        else:
            from_upload += 1
        if run.submitted_at != new_sub:
            run.submitted_at = new_sub
            updated += 1
    if updated:
        await db.commit()
    return {
        "total": len(rows),
        "updated": updated,
        "from_delivery": from_delivery,
        "from_upload_fallback": from_upload,
        "missing_delivery": from_upload,
    }


async def count_dcs_delivery_time_coverage(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
) -> dict:
    """单独统计有/无有效「交付时间」的测序记录条数（按权限与项目，不按时间窗）。"""
    stmt = select(DcslimsSequencingRun.raw, DcslimsSequencingRun.entered_at)
    if project_id:
        stmt = stmt.where(DcslimsSequencingRun.project_id == project_id)
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    rows = (await db.execute(stmt)).all()
    with_delivery = 0
    missing = 0
    for raw, _entered in rows:
        if extract_dcs_delivery_at(raw if isinstance(raw, dict) else None):
            with_delivery += 1
        else:
            missing += 1
    return {
        "total_rows": len(rows),
        "with_delivery": with_delivery,
        "missing_delivery": missing,
        "note": "DCSLIMS 统计时间优先取表格「交付时间」；缺失或无法解析时回退上传时间",
    }
