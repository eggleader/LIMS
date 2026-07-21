"""样本级测序进度（以 BRMS 样本为准，按送样时间筛选 BRMS  cohort）。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrmsSample, DcslimsSequencingRun
from app.services.submitted_at_util import stats_time_column


def _filter_projects(stmt, model, allowed_ids: list[str] | None):
    if allowed_ids is None:
        return stmt
    if not allowed_ids:
        return stmt.where(False)
    return stmt.where(model.project_id.in_(allowed_ids))


DELIVERED = "已交付"


def _scoped_brms_select(
    allowed_ids: list[str] | None,
    project_id: str | None,
    start: datetime | None,
    end: datetime | None,
):
    """与统计窗口一致的 BRMS 子集（用于子查询，避免 IN 列表超 PostgreSQL 参数上限）。"""
    stmt = select(BrmsSample.id, BrmsSample.sample_name)
    if start is not None and end is not None:
        brms_t = stats_time_column(BrmsSample.submitted_at, BrmsSample.entered_at)
        stmt = stmt.where(brms_t >= start, brms_t < end)
    if project_id:
        stmt = stmt.where(BrmsSample.project_id == project_id)
    return _filter_projects(stmt, BrmsSample, allowed_ids)


async def compute_sequencing_progress(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None,
    start: datetime | None,
    end: datetime | None,
) -> dict:
    """
    在送样时间窗口内的 BRMS 样本中，统计测序完成情况（start/end 均为 None 表示全部）。
    DCS 记录不按送样时间再筛一遍（测序录入时间往往晚于 BRMS 送样日）。
    """
    brms_stmt = _scoped_brms_select(allowed_ids, project_id, start, end)
    brms_rows = (await db.execute(brms_stmt)).all()

    if not brms_rows:
        return {
            "total_samples": 0,
            "completed": 0,
            "in_progress": 0,
            "not_started": 0,
            "items": [],
        }

    # 用子查询匹配，避免把数万个 id/name 展成绑定参数（asyncpg 上限 32767）
    brms_id_sq = _scoped_brms_select(allowed_ids, project_id, start, end).with_only_columns(BrmsSample.id)
    brms_name_sq = _scoped_brms_select(allowed_ids, project_id, start, end).with_only_columns(
        BrmsSample.sample_name
    )
    match = or_(
        DcslimsSequencingRun.brms_sample_id.in_(brms_id_sq),
        DcslimsSequencingRun.sample_name.in_(brms_name_sq),
    )

    dcs_base = select(
        DcslimsSequencingRun.brms_sample_id,
        DcslimsSequencingRun.sample_name,
        DcslimsSequencingRun.delivery_status,
    ).where(match)
    if project_id:
        dcs_base = dcs_base.where(DcslimsSequencingRun.project_id == project_id)
    dcs_base = _filter_projects(dcs_base, DcslimsSequencingRun, allowed_ids)

    delivered_ids: set[str] = set()
    delivered_names: set[str] = set()
    any_ids: set[str] = set()
    any_names: set[str] = set()

    for bid, sname, status in (await db.execute(dcs_base)).all():
        if bid:
            any_ids.add(bid)
            if status == DELIVERED:
                delivered_ids.add(bid)
        if sname:
            sn = str(sname).strip()
            any_names.add(sn)
            if status == DELIVERED:
                delivered_names.add(sn)

    completed = 0
    in_progress = 0
    not_started = 0

    for bid, sname in brms_rows:
        sn = str(sname).strip() if sname else ""
        has_any = (bid and bid in any_ids) or (sn and sn in any_names)
        is_done = (bid and bid in delivered_ids) or (sn and sn in delivered_names)
        if is_done:
            completed += 1
        elif has_any:
            in_progress += 1
        else:
            not_started += 1

    items = [
        {"name": "已完成测序", "count": completed, "key": "completed"},
        {"name": "测序进行中", "count": in_progress, "key": "in_progress"},
        {"name": "未测序", "count": not_started, "key": "not_started"},
    ]

    return {
        "total_samples": len(brms_rows),
        "completed": completed,
        "in_progress": in_progress,
        "not_started": not_started,
        "items": items,
    }
