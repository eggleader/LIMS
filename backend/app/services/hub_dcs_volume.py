"""DCSLIMS 测序数据量统计（samBaseNum Gb / samReadNum Mb）。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import filter_stmt_by_projects
from app.models import DcslimsSequencingRun
from app.services.dcs_record_sync import DCS_DELIVERY_TERMINATED
from app.services.module_services import _to_float
from app.services.submitted_at_util import stats_time_column

_BASE_KEYS = ("samBaseNum", "BaseNum")
_READ_KEYS = ("samReadNum", "ReadNum")


def _positive_float(v) -> float | None:
    f = _to_float(v)
    if f is None or f <= 0:
        return None
    return f


def extract_sam_base_gb(run: DcslimsSequencingRun) -> float | None:
    """测序碱基量（Gb）：优先 samBaseNum，回退 BaseNum / raw_data_gb。"""
    if run.raw_data_gb is not None:
        v = _positive_float(run.raw_data_gb)
        if v is not None:
            return v
    raw = run.raw if isinstance(run.raw, dict) else {}
    for key in _BASE_KEYS:
        v = _positive_float(raw.get(key))
        if v is not None:
            return v
    return None


def extract_sam_read_mb(run: DcslimsSequencingRun) -> float | None:
    """测序 Read 量（Mb）：优先 samReadNum，回退 ReadNum。"""
    raw = run.raw if isinstance(run.raw, dict) else {}
    for key in _READ_KEYS:
        v = _positive_float(raw.get(key))
        if v is not None:
            return v
    return None


def row_has_read_data(run: DcslimsSequencingRun) -> bool:
    """有测序数据：以 samReadNum（回退 ReadNum）为准。"""
    return extract_sam_read_mb(run) is not None


def row_has_seq_data(run: DcslimsSequencingRun) -> bool:
    return row_has_read_data(run) or extract_sam_base_gb(run) is not None


def _scoped_dcs_stmt(
    allowed_ids: list[str] | None,
    project_id: str | None,
    start: datetime | None,
    end: datetime | None,
):
    stmt = (
        select(DcslimsSequencingRun)
        .where(
            DcslimsSequencingRun.production_sample_id.isnot(None),
            DcslimsSequencingRun.production_sample_id != "",
            DcslimsSequencingRun.delivery_status != DCS_DELIVERY_TERMINATED,
        )
    )
    if project_id:
        stmt = stmt.where(DcslimsSequencingRun.project_id == project_id)
    if start is not None and end is not None:
        tcol = stats_time_column(DcslimsSequencingRun.submitted_at, DcslimsSequencingRun.entered_at)
        stmt = stmt.where(tcol >= start, tcol < end)
    return filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)


async def compute_dcs_data_volume(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    project_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict:
    """
    按生产样品编号（样本）聚合：
    - 有测序数据 = 至少一条记录含 samReadNum；
    - 总和 = 各样本下记录之和的合计；
    - 平均 = 总和 / 有数据样本数（非按记录条数平均）。
    """
    stmt = _scoped_dcs_stmt(allowed_ids, project_id, start, end)
    runs = (await db.execute(stmt)).scalars().all()

    sample_read_sum: dict[str, float] = defaultdict(float)
    sample_base_sum: dict[str, float] = defaultdict(float)
    all_samples: set[str] = set()
    rows_with_read = 0
    rows_without_read = 0

    for run in runs:
        prod = str(run.production_sample_id).strip()
        all_samples.add(prod)
        has_read = row_has_read_data(run)
        if has_read:
            rows_with_read += 1
        else:
            rows_without_read += 1

        read = extract_sam_read_mb(run)
        if read is not None:
            sample_read_sum[prod] += read
        base = extract_sam_base_gb(run)
        if base is not None:
            sample_base_sum[prod] += base

    samples_with_read = set(sample_read_sum.keys())
    samples_with_base = set(sample_base_sum.keys())
    samples_without_read = len(all_samples) - len(samples_with_read)

    def _round(v: float | None, nd: int = 2) -> float | None:
        if v is None:
            return None
        return round(v, nd)

    read_per_sample = [sample_read_sum[p] for p in samples_with_read]
    base_per_sample = [sample_base_sum[p] for p in samples_with_base]
    read_total = sum(read_per_sample) if read_per_sample else None
    base_total = sum(base_per_sample) if base_per_sample else None

    return {
        "production_samples_total": len(all_samples),
        "with_data_count": len(samples_with_read),
        "without_data_count": samples_without_read,
        "rows_with_read_num": rows_with_read,
        "rows_without_read_num": rows_without_read,
        "samples_with_read_num": len(samples_with_read),
        "samples_without_read_num": samples_without_read,
        "samples_with_base_num": len(samples_with_base),
        "sequencing_rows_total": len(runs),
        "rows_with_data": rows_with_read,
        "rows_without_data": rows_without_read,
        "sam_base_num": {
            "unit": "Tb",
            "raw_unit": "Gb",
            "samples_with_value": len(samples_with_base),
            "rows_with_value": sum(1 for r in runs if extract_sam_base_gb(r) is not None),
            "total": _round(base_total / 1000 if base_total is not None else None),
            "average": _round(base_total / len(samples_with_base) / 1000)
            if samples_with_base
            else None,
            "total_gb": _round(base_total),
            "average_gb": _round(base_total / len(samples_with_base)) if samples_with_base else None,
        },
        "sam_read_num": {
            "unit": "Gb",
            "raw_unit": "Mb",
            "samples_with_value": len(samples_with_read),
            "rows_with_value": rows_with_read,
            "total": _round(read_total / 1000 if read_total is not None else None),
            "average": _round(read_total / len(samples_with_read) / 1000)
            if samples_with_read
            else None,
            "total_mb": _round(read_total),
            "average_mb": _round(read_total / len(samples_with_read)) if samples_with_read else None,
        },
        "field_notes": {
            "base": "samBaseNum（回退 BaseNum / raw_data_gb）",
            "read": "samReadNum（回退 ReadNum）",
            "with_data_basis": "production_sample_id_with_samReadNum",
            "average_basis": "per_production_sample_id",
            "sample_basis": "production_sample_id",
            "excludes_delivery_status": DCS_DELIVERY_TERMINATED,
        },
    }
