"""实验管理列表查询。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.deps import filter_stmt_by_projects
from app.importers.lab_experiment import LabExperimentImporter
from app.models import ImportLog, LabExperimentRecord
from app.schemas.record_list import RecordListQuery
from app.services.record_presenter import serialize_labexp_list
from app.services.submitted_at_util import stats_time_column

LABEXP_SORT = {
    "customer_sample_name": LabExperimentRecord.customer_sample_name,
    "lab_code": LabExperimentRecord.lab_code,
    "experiment_type": LabExperimentRecord.experiment_type,
    "project_name": LabExperimentRecord.project_id,
    "submitted_at": LabExperimentRecord.submitted_at,
    "entered_at": LabExperimentRecord.entered_at,
    "updated_at": LabExperimentRecord.updated_at,
}


def _apply_year(stmt, model, year: int | None):
    if not year:
        return stmt
    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    tcol = stats_time_column(model.submitted_at, model.entered_at)
    return stmt.where(tcol >= start, tcol < end)


def _order(stmt, sort_by: str | None, sort_order: str, default_col):
    col = LABEXP_SORT.get(sort_by or "", default_col)
    if sort_order == "asc":
        return stmt.order_by(col.asc().nulls_last())
    return stmt.order_by(col.desc().nulls_last())


async def list_labexp(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    query: RecordListQuery,
) -> dict[str, Any]:
    stmt = select(LabExperimentRecord).options(
        joinedload(LabExperimentRecord.project),
        joinedload(LabExperimentRecord.brms_sample),
    )
    count_stmt = select(func.count()).select_from(LabExperimentRecord)
    stmt = filter_stmt_by_projects(stmt, LabExperimentRecord, allowed_ids)
    count_stmt = filter_stmt_by_projects(count_stmt, LabExperimentRecord, allowed_ids)

    if query.q:
        flt = LabExperimentRecord.customer_sample_name.ilike(f"%{query.q}%")
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.project_id:
        stmt = stmt.where(LabExperimentRecord.project_id == query.project_id)
        count_stmt = count_stmt.where(LabExperimentRecord.project_id == query.project_id)
    stmt = _apply_year(stmt, LabExperimentRecord, query.year)
    count_stmt = _apply_year(count_stmt, LabExperimentRecord, query.year)

    total = (await db.execute(count_stmt)).scalar() or 0
    stmt = _order(stmt, query.sort_by, query.sort_order, LabExperimentRecord.updated_at)
    offset = (query.page - 1) * query.page_size
    r = await db.execute(stmt.offset(offset).limit(query.page_size))
    items = await serialize_labexp_list(db, list(r.scalars().unique().all()))
    return {"total": total, "page": query.page, "page_size": query.page_size, "items": items}


async def labexp_excel_column_keys(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    scan_limit: int = 400,
) -> list[str]:
    hidden = frozenset({"客户样本名", "系统校验"})
    logs = await db.execute(
        select(ImportLog.error_details)
        .where(ImportLog.module == "LABEXP")
        .order_by(ImportLog.created_at.desc())
        .limit(8)
    )
    for details in logs.scalars().all():
        if isinstance(details, dict) and details.get("columns"):
            return [c for c in details["columns"] if c and c not in hidden]

    for path in (
        Path("/data/user/guojindan/LIMS/example/病原实验管理.xlsx"),
        Path(__file__).resolve().parents[1] / "static/templates/病原实验管理-模板.xlsx",
    ):
        if path.exists():
            cols = LabExperimentImporter().parse(path).columns
            return [c for c in cols if c and c not in hidden]

    from app.services.record_list_service import _ordered_excel_keys

    stmt = select(LabExperimentRecord.raw).order_by(LabExperimentRecord.entered_at.desc())
    stmt = filter_stmt_by_projects(stmt, LabExperimentRecord, allowed_ids)
    r = await db.execute(stmt.limit(scan_limit))
    rows = [row[0] for row in r.all()]
    return _ordered_excel_keys(rows, hidden=hidden)
