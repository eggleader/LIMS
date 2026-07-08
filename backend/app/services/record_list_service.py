"""全库分页、排序、筛选。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import Select, and_, exists, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api.deps import filter_stmt_by_projects
from app.models import BrmsSample, DcslimsSequencingRun, ImportLog, User, ZblimsExtraction
from app.schemas.record_list import RecordListQuery
from app.services.record_presenter import (
    entry_mode_label,
    serialize_brms_list,
    serialize_dcslims_list,
    serialize_zblims_list,
)
from app.services.submitted_at_util import stats_time_column

_STATIC_TEMPLATES = Path(__file__).resolve().parents[1] / "static/templates"


def _apply_year_filter(stmt: Select, model, year: int | None) -> Select:
    if not year:
        return stmt
    from datetime import datetime

    start = datetime(year, 1, 1)
    end = datetime(year + 1, 1, 1)
    tcol = stats_time_column(model.submitted_at, model.entered_at)
    return stmt.where(tcol >= start, tcol < end)


# BRMS 可排序列（系统字段）
BRMS_SORT: dict[str, Any] = {
    "sample_name": BrmsSample.sample_name,
    "sample_kind": BrmsSample.sample_kind,
    "host_species": BrmsSample.host_species,
    "tissue_type": BrmsSample.tissue_type,
    "region": BrmsSample.region,
    "submitted_at": BrmsSample.submitted_at,
    "entered_at": BrmsSample.entered_at,
    "updated_at": BrmsSample.updated_at,
}

BRMS_FILTER_COLS: dict[str, Any] = {
    **BRMS_SORT,
    "lifecycle_label": None,  # 特殊处理
    "entry_mode": None,
    "uploaded_by_name": None,
    "project_name": None,
}

ZBLIMS_SORT: dict[str, Any] = {
    "customer_sample_name": ZblimsExtraction.customer_sample_name,
    "derivative_code": ZblimsExtraction.derivative_code,
    "sample_code": ZblimsExtraction.sample_code,
    "batch_no": ZblimsExtraction.batch_no,
    "concentration": ZblimsExtraction.concentration,
    "rin": ZblimsExtraction.rin,
    "link_status": ZblimsExtraction.link_status,
    "submitted_at": ZblimsExtraction.submitted_at,
    "entered_at": ZblimsExtraction.entered_at,
    "updated_at": ZblimsExtraction.updated_at,
}

# Excel 列：按导入/录入顺序（首见优先），非字母序
_HIDDEN_BRMS_EXCEL = frozenset({"单次序号", "序号"})


def _ordered_excel_keys(
    rows: list[Any],
    *,
    hidden: frozenset[str] = frozenset(),
) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        for k in raw:
            ks = str(k).strip()
            if not ks or ks.startswith("_") or ks in hidden or ks in seen:
                continue
            seen.add(ks)
            order.append(ks)
    return order


def _append_unique_columns(order: list[str], cols: list[str] | None, *, hidden: frozenset[str]) -> None:
    seen = set(order)
    for c in cols or []:
        ks = str(c).strip()
        if not ks or ks in hidden or ks in seen:
            continue
        seen.add(ks)
        order.append(ks)


async def _columns_from_import_logs(
    db: AsyncSession,
    module: str,
    *,
    limit: int = 12,
) -> list[str]:
    logs = await db.execute(
        select(ImportLog.error_details)
        .where(ImportLog.module == module)
        .order_by(ImportLog.created_at.desc())
        .limit(limit)
    )
    for details in logs.scalars().all():
        if isinstance(details, dict) and details.get("columns"):
            cols = [str(c).strip() for c in details["columns"] if c and str(c).strip()]
            if cols:
                return cols
    return []


def _template_brms_columns() -> list[str]:
    from app.importers.brms_bgi import BrmsBgiImporter

    imp = BrmsBgiImporter()
    order: list[str] = []
    seen: set[str] = set()
    paths = [
        _STATIC_TEMPLATES / "华大送样表格（模版）.xlsx",
        Path("/data/LIMS/example/华大送样表格-模板.xlsx"),
        Path("/data/LIMS/example/华大送样表格-模板（核酸）.xlsx"),
    ]
    for path in paths:
        if not path.exists():
            continue
        for c in imp.parse(path).columns:
            ks = str(c).strip()
            if ks and ks not in seen:
                seen.add(ks)
                order.append(ks)
    return order


def _template_zblims_columns() -> list[str]:
    from app.importers.extraction_qc import ExtractionQcImporter

    path = _STATIC_TEMPLATES / "SPRT-提取质检-模板.xlsx"
    if not path.exists():
        path = Path("/data/LIMS/example/SPRT260427005-提取质检-蚊48.xlsx")
    if not path.exists():
        return []
    return [c for c in ExtractionQcImporter().parse(path).columns if c]


def _template_dcs_columns() -> list[str]:
    from app.importers.sequencing_bgi import BgiSequencingImporter

    path = _STATIC_TEMPLATES / "DCSLIMS-测序数据-模板.xlsx"
    if not path.exists():
        path = Path("/data/LIMS/example/DCSLIMS-测序数据-20260428-W260330025-厦大.xlsx")
    if not path.exists():
        return []
    return [c for c in BgiSequencingImporter().parse(path).columns if c]


async def _resolve_excel_column_keys(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    *,
    module: str,
    model,
    hidden: frozenset[str],
    template_fn,
    scan_limit: int = 400,
) -> list[str]:
    order: list[str] = await _columns_from_import_logs(db, module)
    if not order:
        order = template_fn()
    stmt = select(model.raw).order_by(model.entered_at.desc())
    stmt = filter_stmt_by_projects(stmt, model, allowed_ids)
    r = await db.execute(stmt.limit(scan_limit))
    rows = [row[0] for row in r.all()]
    if not order:
        return _ordered_excel_keys(rows, hidden=hidden)
    _append_unique_columns(order, _ordered_excel_keys(rows, hidden=hidden), hidden=hidden)
    return [c for c in order if c not in hidden]


DCS_SORT: dict[str, Any] = {
    "sample_name": DcslimsSequencingRun.sample_name,
    "run_index": DcslimsSequencingRun.run_index,
    "production_sample_id": DcslimsSequencingRun.production_sample_id,
    "delivery_status": DcslimsSequencingRun.delivery_status,
    "library_code": DcslimsSequencingRun.library_code,
    "submitted_at": DcslimsSequencingRun.submitted_at,
    "entered_at": DcslimsSequencingRun.entered_at,
    "updated_at": DcslimsSequencingRun.updated_at,
}


def _json_text(model, key: str):
    return model.raw[key].as_string()


def _parse_filters(raw: str | None) -> dict[str, list[str]]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        out: dict[str, list[str]] = {}
        for k, v in data.items():
            if isinstance(v, list):
                out[str(k)] = [str(x) for x in v if x is not None and str(x) != ""]
            elif v is not None and str(v) != "":
                out[str(k)] = [str(v)]
        return out
    except json.JSONDecodeError:
        return {}


def _lifecycle_label_to_code(label: str) -> str | None:
    m = {"在库": "in_stock", "提取": "extraction", "测序": "sequencing"}
    return m.get(label.strip())


def _brms_has_sequencing():
    return or_(
        exists(
            select(DcslimsSequencingRun.id).where(
                DcslimsSequencingRun.brms_sample_id == BrmsSample.id
            )
        ),
        exists(
            select(DcslimsSequencingRun.id).where(
                DcslimsSequencingRun.sample_name == BrmsSample.sample_name
            )
        ),
    )


def _brms_has_extraction_only():
    return and_(_brms_has_extraction(), not_(_brms_has_sequencing()))


def _brms_has_extraction():
    return or_(
        exists(
            select(ZblimsExtraction.id).where(
                ZblimsExtraction.brms_sample_id == BrmsSample.id
            )
        ),
        exists(
            select(ZblimsExtraction.id).where(
                ZblimsExtraction.customer_sample_name == BrmsSample.sample_name
            )
        ),
    )


def _brms_in_stock_only():
    return and_(not_(_brms_has_sequencing()), not_(_brms_has_extraction()))


def _apply_brms_filters(stmt: Select, filters: dict[str, list[str]]) -> Select:
    for prop, values in filters.items():
        if not values:
            continue
        if prop == "id":
            stmt = stmt.where(BrmsSample.id.in_(values))
            continue
        if prop == "lifecycle_label":
            parts = []
            for v in values:
                code = _lifecycle_label_to_code(v) or v
                if code == "sequencing":
                    parts.append(_brms_has_sequencing())
                elif code == "extraction":
                    parts.append(_brms_has_extraction_only())
                elif code == "in_stock":
                    parts.append(_brms_in_stock_only())
            if parts:
                stmt = stmt.where(or_(*parts))
            continue
        if prop == "entry_mode":
            modes = set(values)
            conds = []
            if "批量上传" in modes:
                conds.append(
                    and_(
                        BrmsSample.source_file.isnot(None),
                        ~BrmsSample.source_file.in_(("manual", "手动录入")),
                        ~BrmsSample.source_file.ilike("%manual%"),
                    )
                )
            if "手动录入" in modes:
                conds.append(
                    or_(
                        BrmsSample.source_file.is_(None),
                        BrmsSample.source_file.in_(("manual", "手动录入")),
                        BrmsSample.source_file.ilike("%manual%"),
                    )
                )
            if conds:
                stmt = stmt.where(or_(*conds))
            continue
        if prop.startswith("excel:"):
            key = prop[6:]
            col = _json_text(BrmsSample, key)
            stmt = stmt.where(col.in_(values))
            continue
        col = BRMS_FILTER_COLS.get(prop)
        if col is not None:
            stmt = stmt.where(col.in_(values))
    return stmt


def _apply_zblims_filters(stmt: Select, filters: dict[str, list[str]]) -> Select:
    for prop, values in filters.items():
        if not values:
            continue
        if prop == "id":
            stmt = stmt.where(ZblimsExtraction.id.in_(values))
            continue
        if prop.startswith("excel:"):
            stmt = stmt.where(_json_text(ZblimsExtraction, prop[6:]).in_(values))
            continue
        col = ZBLIMS_SORT.get(prop)
        if col is not None:
            stmt = stmt.where(col.in_(values))
    return stmt


def _apply_dcs_filters(stmt: Select, filters: dict[str, list[str]]) -> Select:
    for prop, values in filters.items():
        if not values:
            continue
        if prop == "id":
            stmt = stmt.where(DcslimsSequencingRun.id.in_(values))
            continue
        if prop.startswith("excel:"):
            stmt = stmt.where(_json_text(DcslimsSequencingRun, prop[6:]).in_(values))
            continue
        col = DCS_SORT.get(prop)
        if col is not None:
            stmt = stmt.where(col.in_(values))
    return stmt


def _order(stmt: Select, model, sort_map: dict, sort_by: str | None, sort_order: str, default_col):
    col = default_col
    if sort_by:
        if sort_by.startswith("excel:"):
            key = sort_by[6:]
            col = model.raw[key].as_string()
        else:
            col = sort_map.get(sort_by, default_col)
    if sort_order == "asc":
        return stmt.order_by(col.asc().nulls_last())
    return stmt.order_by(col.desc().nulls_last())


async def list_brms(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    query: RecordListQuery,
) -> dict[str, Any]:
    stmt = select(BrmsSample).options(joinedload(BrmsSample.project))
    count_stmt = select(func.count()).select_from(BrmsSample)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    count_stmt = filter_stmt_by_projects(count_stmt, BrmsSample, allowed_ids)

    if query.q:
        flt = BrmsSample.sample_name.ilike(f"%{query.q}%")
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.kind:
        stmt = stmt.where(BrmsSample.sample_kind == query.kind)
        count_stmt = count_stmt.where(BrmsSample.sample_kind == query.kind)
    if query.project_id:
        stmt = stmt.where(BrmsSample.project_id == query.project_id)
        count_stmt = count_stmt.where(BrmsSample.project_id == query.project_id)
    stmt = _apply_year_filter(stmt, BrmsSample, query.year)
    count_stmt = _apply_year_filter(count_stmt, BrmsSample, query.year)

    stmt = _apply_brms_filters(stmt, query.filters)
    count_stmt = _apply_brms_filters(count_stmt, query.filters)

    total = (await db.execute(count_stmt)).scalar() or 0
    stmt = _order(stmt, BrmsSample, BRMS_SORT, query.sort_by, query.sort_order, BrmsSample.updated_at)
    offset = (query.page - 1) * query.page_size
    r = await db.execute(stmt.offset(offset).limit(query.page_size))
    items = await serialize_brms_list(db, list(r.scalars().unique().all()))
    return {
        "total": total,
        "page": query.page,
        "page_size": query.page_size,
        "items": items,
    }


async def list_zblims(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    query: RecordListQuery,
) -> dict[str, Any]:
    stmt = select(ZblimsExtraction).options(joinedload(ZblimsExtraction.project))
    count_stmt = select(func.count()).select_from(ZblimsExtraction)
    stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
    count_stmt = filter_stmt_by_projects(count_stmt, ZblimsExtraction, allowed_ids)

    if query.sample_name:
        flt = ZblimsExtraction.customer_sample_name == query.sample_name.strip()
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.q:
        flt = ZblimsExtraction.customer_sample_name.ilike(f"%{query.q}%")
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.project_id:
        stmt = stmt.where(ZblimsExtraction.project_id == query.project_id)
        count_stmt = count_stmt.where(ZblimsExtraction.project_id == query.project_id)
    stmt = _apply_year_filter(stmt, ZblimsExtraction, query.year)
    count_stmt = _apply_year_filter(count_stmt, ZblimsExtraction, query.year)

    stmt = _apply_zblims_filters(stmt, query.filters)
    count_stmt = _apply_zblims_filters(count_stmt, query.filters)

    total = (await db.execute(count_stmt)).scalar() or 0
    stmt = _order(
        stmt, ZblimsExtraction, ZBLIMS_SORT, query.sort_by, query.sort_order, ZblimsExtraction.updated_at
    )
    offset = (query.page - 1) * query.page_size
    r = await db.execute(stmt.offset(offset).limit(query.page_size))
    items = await serialize_zblims_list(db, list(r.scalars().unique().all()))
    return {"total": total, "page": query.page, "page_size": query.page_size, "items": items}


async def list_dcslims(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    query: RecordListQuery,
) -> dict[str, Any]:
    stmt = select(DcslimsSequencingRun).options(joinedload(DcslimsSequencingRun.project))
    count_stmt = select(func.count()).select_from(DcslimsSequencingRun)
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    count_stmt = filter_stmt_by_projects(count_stmt, DcslimsSequencingRun, allowed_ids)

    if query.sample_name:
        flt = DcslimsSequencingRun.sample_name == query.sample_name.strip()
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.q:
        flt = DcslimsSequencingRun.sample_name.ilike(f"%{query.q}%")
        stmt = stmt.where(flt)
        count_stmt = count_stmt.where(flt)
    if query.project_id:
        stmt = stmt.where(DcslimsSequencingRun.project_id == query.project_id)
        count_stmt = count_stmt.where(DcslimsSequencingRun.project_id == query.project_id)
    stmt = _apply_year_filter(stmt, DcslimsSequencingRun, query.year)
    count_stmt = _apply_year_filter(count_stmt, DcslimsSequencingRun, query.year)

    stmt = _apply_dcs_filters(stmt, query.filters)
    count_stmt = _apply_dcs_filters(count_stmt, query.filters)

    total = (await db.execute(count_stmt)).scalar() or 0
    stmt = _order(
        stmt,
        DcslimsSequencingRun,
        DCS_SORT,
        query.sort_by,
        query.sort_order,
        DcslimsSequencingRun.updated_at,
    )
    offset = (query.page - 1) * query.page_size
    r = await db.execute(stmt.offset(offset).limit(query.page_size))
    items = await serialize_dcslims_list(db, list(r.scalars().unique().all()))
    return {"total": total, "page": query.page, "page_size": query.page_size, "items": items}


async def brms_excel_column_keys(
    db: AsyncSession, allowed_ids: list[str] | None, scan_limit: int = 400
) -> list[str]:
    return await _resolve_excel_column_keys(
        db,
        allowed_ids,
        module="BRMS",
        model=BrmsSample,
        hidden=_HIDDEN_BRMS_EXCEL,
        template_fn=_template_brms_columns,
        scan_limit=scan_limit,
    )


def _brms_base_stmt(allowed_ids: list[str] | None, filters: dict[str, list[str]] | None) -> Select:
    stmt = select(BrmsSample)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    if filters:
        stmt = _apply_brms_filters(stmt, filters)
    return stmt


async def facet_brms(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    field: str,
    q: str | None,
    limit: int = 40,
    filters: dict[str, list[str]] | None = None,
) -> list[str]:
    """全库字段去重值（供筛选下拉）。"""
    other = {k: v for k, v in (filters or {}).items() if k != field}

    if field == "lifecycle_label":
        return [x for x in ["在库", "提取", "测序"] if not q or q in x]

    if field == "entry_mode":
        return ["批量上传", "手动录入"]

    if field.startswith("excel:"):
        col = _json_text(BrmsSample, field[6:])
        stmt = select(col).select_from(BrmsSample)
        stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
        stmt = _apply_brms_filters(stmt, other)
        stmt = stmt.where(col.isnot(None)).distinct()
        if q:
            stmt = stmt.where(col.ilike(f"%{q}%"))
        r = await db.execute(stmt.order_by(col).limit(limit))
        return [str(row[0]) for row in r.all() if row[0] is not None]

    col = BRMS_SORT.get(field)
    if col is None:
        return []
    stmt = select(col).select_from(BrmsSample)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    stmt = _apply_brms_filters(stmt, other)
    stmt = stmt.where(col.isnot(None)).distinct()
    if q:
        stmt = stmt.where(col.ilike(f"%{q}%"))
    r = await db.execute(stmt.order_by(col).limit(limit))
    return [str(row[0]) for row in r.all() if row[0] is not None]


async def zblims_excel_column_keys(
    db: AsyncSession, allowed_ids: list[str] | None, scan_limit: int = 400
) -> list[str]:
    return await _resolve_excel_column_keys(
        db,
        allowed_ids,
        module="ZBLIMS",
        model=ZblimsExtraction,
        hidden=frozenset(),
        template_fn=_template_zblims_columns,
        scan_limit=scan_limit,
    )


async def dcs_excel_column_keys(
    db: AsyncSession, allowed_ids: list[str] | None, scan_limit: int = 400
) -> list[str]:
    return await _resolve_excel_column_keys(
        db,
        allowed_ids,
        module="DCSLIMS",
        model=DcslimsSequencingRun,
        hidden=frozenset(),
        template_fn=_template_dcs_columns,
        scan_limit=scan_limit,
    )


async def facet_zblims(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    field: str,
    q: str | None,
    limit: int = 40,
    filters: dict[str, list[str]] | None = None,
    sample_name: str | None = None,
) -> list[str]:
    other = {k: v for k, v in (filters or {}).items() if k != field}
    if field.startswith("excel:"):
        col = _json_text(ZblimsExtraction, field[6:])
        stmt = select(col).select_from(ZblimsExtraction)
        stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
        if sample_name:
            stmt = stmt.where(ZblimsExtraction.customer_sample_name == sample_name.strip())
        stmt = _apply_zblims_filters(stmt, other)
        stmt = stmt.where(col.isnot(None)).distinct()
        if q:
            stmt = stmt.where(col.ilike(f"%{q}%"))
        r = await db.execute(stmt.order_by(col).limit(limit))
        return [str(row[0]) for row in r.all() if row[0] is not None]
    col = ZBLIMS_SORT.get(field)
    if col is None:
        return []
    stmt = select(col).select_from(ZblimsExtraction)
    stmt = filter_stmt_by_projects(stmt, ZblimsExtraction, allowed_ids)
    if sample_name:
        stmt = stmt.where(ZblimsExtraction.customer_sample_name == sample_name.strip())
    stmt = _apply_zblims_filters(stmt, other)
    stmt = stmt.where(col.isnot(None)).distinct()
    if q:
        stmt = stmt.where(col.ilike(f"%{q}%"))
    r = await db.execute(stmt.order_by(col).limit(limit))
    return [str(row[0]) for row in r.all() if row[0] is not None]


async def facet_dcslims(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    field: str,
    q: str | None,
    limit: int = 40,
    filters: dict[str, list[str]] | None = None,
    sample_name: str | None = None,
) -> list[str]:
    other = {k: v for k, v in (filters or {}).items() if k != field}
    if field.startswith("excel:"):
        col = _json_text(DcslimsSequencingRun, field[6:])
        stmt = select(col).select_from(DcslimsSequencingRun)
        stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
        if sample_name:
            stmt = stmt.where(DcslimsSequencingRun.sample_name == sample_name.strip())
        stmt = _apply_dcs_filters(stmt, other)
        stmt = stmt.where(col.isnot(None)).distinct()
        if q:
            stmt = stmt.where(col.ilike(f"%{q}%"))
        r = await db.execute(stmt.order_by(col).limit(limit))
        return [str(row[0]) for row in r.all() if row[0] is not None]
    col = DCS_SORT.get(field)
    if col is None:
        return []
    stmt = select(col).select_from(DcslimsSequencingRun)
    stmt = filter_stmt_by_projects(stmt, DcslimsSequencingRun, allowed_ids)
    if sample_name:
        stmt = stmt.where(DcslimsSequencingRun.sample_name == sample_name.strip())
    stmt = _apply_dcs_filters(stmt, other)
    stmt = stmt.where(col.isnot(None)).distinct()
    if q:
        stmt = stmt.where(col.ilike(f"%{q}%"))
    r = await db.execute(stmt.order_by(col).limit(limit))
    return [str(row[0]) for row in r.all() if row[0] is not None]


async def brms_record_ids(
    db: AsyncSession,
    allowed_ids: list[str] | None,
    query: RecordListQuery,
    cap: int = 50000,
) -> list[str]:
    stmt = select(BrmsSample.id)
    stmt = filter_stmt_by_projects(stmt, BrmsSample, allowed_ids)
    if query.q:
        stmt = stmt.where(BrmsSample.sample_name.ilike(f"%{query.q}%"))
    if query.kind:
        stmt = stmt.where(BrmsSample.sample_kind == query.kind)
    if query.project_id:
        stmt = stmt.where(BrmsSample.project_id == query.project_id)
    stmt = _apply_brms_filters(stmt, query.filters)
    r = await db.execute(stmt.limit(cap))
    return [row[0] for row in r.all()]
