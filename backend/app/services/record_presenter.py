"""列表/枢纽：记录展示字段组装。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.models import BrmsSample, DcslimsSequencingRun, ImportLog, User, ZblimsExtraction
from app.services.dcs_record_sync import merge_dcs_excel_fields
from app.services.submitted_at_util import extract_dcs_delivery_at

LIFECYCLE_LABELS = {"in_stock": "在库", "extraction": "提取", "sequencing": "测序"}


def entry_mode_label(source_file: str | None) -> str:
    if not source_file:
        return "手动录入"
    s = str(source_file).strip().lower()
    if s in ("manual", "手动录入", "手动") or "manual" in s or s == "手动录入":
        return "手动录入"
    return "批量上传"


def _fmt_dt(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def _uploader_name(user: User | None) -> str | None:
    if not user:
        return None
    return user.full_name or user.username


async def _load_import_uploaders(
    db: AsyncSession, log_ids: set[str]
) -> dict[str, dict[str, Any]]:
    if not log_ids:
        return {}
    r = await db.execute(
        select(ImportLog)
        .where(ImportLog.id.in_(log_ids))
        .options(joinedload(ImportLog.uploader))
    )
    out: dict[str, dict[str, Any]] = {}
    for log in r.scalars().all():
        u = log.uploader
        out[log.id] = {
            "uploaded_by": log.uploaded_by,
            "uploaded_by_name": _uploader_name(u),
            "uploaded_by_username": u.username if u else None,
            "entry_mode": entry_mode_label(log.file_name),
        }
    return out


async def _brms_lifecycle_maps(
    db: AsyncSession, samples: list[BrmsSample]
) -> dict[str, str]:
    """sample_id -> lifecycle code."""
    if not samples:
        return {}
    ids = [s.id for s in samples]
    names = list({s.sample_name for s in samples})

    zbl_ids: set[str] = set()
    zbl_names: set[str] = set()
    r1 = await db.execute(
        select(ZblimsExtraction.brms_sample_id, ZblimsExtraction.customer_sample_name).where(
            ZblimsExtraction.brms_sample_id.in_(ids)
        )
    )
    for bid, cname in r1.all():
        if bid:
            zbl_ids.add(bid)
        if cname:
            zbl_names.add(str(cname).strip())

    r1b = await db.execute(
        select(ZblimsExtraction.customer_sample_name).where(
            ZblimsExtraction.customer_sample_name.in_(names)
        )
    )
    zbl_names.update(str(row[0]).strip() for row in r1b.all() if row[0])

    dcs_ids: set[str] = set()
    dcs_names: set[str] = set()
    r2 = await db.execute(
        select(DcslimsSequencingRun.brms_sample_id, DcslimsSequencingRun.sample_name).where(
            DcslimsSequencingRun.brms_sample_id.in_(ids)
        )
    )
    for bid, sname in r2.all():
        if bid:
            dcs_ids.add(bid)
        if sname:
            dcs_names.add(str(sname).strip())

    r2b = await db.execute(
        select(DcslimsSequencingRun.sample_name).where(DcslimsSequencingRun.sample_name.in_(names))
    )
    dcs_names.update(str(row[0]).strip() for row in r2b.all() if row[0])

    result: dict[str, str] = {}
    for s in samples:
        if s.id in dcs_ids or s.sample_name in dcs_names:
            result[s.id] = "sequencing"
        elif s.id in zbl_ids or s.sample_name in zbl_names:
            result[s.id] = "extraction"
        else:
            result[s.id] = "in_stock"
    return result


def _format_excel_display_value(v: Any) -> Any:
    if isinstance(v, (int, float)) and float(v) > 10000:
        from app.services.submitted_at_util import normalize_collection_date

        norm = normalize_collection_date(v)
        if norm:
            return norm
    return v


def _excel_fields(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw or not isinstance(raw, dict):
        return {}
    skip = {"_row_id", "_selected", "_errors"}
    return {
        str(k): _format_excel_display_value(v)
        for k, v in raw.items()
        if k not in skip and not str(k).startswith("_")
    }


def _meta_block(
    *,
    entry_mode: str,
    uploaded_by_name: str | None,
    submitted_at: datetime | None,
    entered_at: datetime | None,
    updated_at: datetime | None,
    project_id: str | None,
    project_name: str | None,
    project_color: str | None,
) -> dict[str, Any]:
    return {
        "entry_mode": entry_mode,
        "uploaded_by_name": uploaded_by_name or "—",
        "submitted_at": _fmt_dt(submitted_at),
        "entered_at": _fmt_dt(entered_at),
        "updated_at": _fmt_dt(updated_at),
        "project_id": project_id,
        "project_name": project_name,
        "project_color": project_color,
    }


async def serialize_brms_list(db: AsyncSession, samples: list[BrmsSample]) -> list[dict[str, Any]]:
    log_ids = {s.import_log_id for s in samples if s.import_log_id}
    uploaders = await _load_import_uploaders(db, log_ids)
    lifecycle = await _brms_lifecycle_maps(db, samples)
    items: list[dict[str, Any]] = []
    for s in samples:
        proj = s.project
        up = uploaders.get(s.import_log_id or "", {})
        lc = lifecycle.get(s.id, "in_stock")
        excel = _excel_fields(s.raw)
        items.append(
            {
                "id": s.id,
                "sample_name": s.sample_name,
                "sample_kind": s.sample_kind,
                "sample_code": s.sample_code,
                "host_species": s.host_species,
                "tissue_type": s.tissue_type,
                "collection_date": s.collection_date,
                "volume": s.volume,
                "container_type": s.container_type,
                "container_spec": s.container_spec,
                "preservative": s.preservative,
                "seq_type_planned": s.seq_type_planned,
                "storage_condition": s.storage_condition,
                "concentration": s.concentration,
                "a280_a260": s.a280_a260,
                "a260_a230": s.a260_a230,
                "rin": s.rin,
                "region": s.region,
                "habitat": s.habitat,
                "notes": s.notes,
                "status": s.status,
                "is_mixed_pool": s.is_mixed_pool,
                "exclude_from_stats": s.exclude_from_stats,
                "lifecycle_status": lc,
                "lifecycle_label": LIFECYCLE_LABELS.get(lc, "在库"),
                "excel_fields": excel,
                "source_file": s.source_file,
                **_meta_block(
                    entry_mode=up.get("entry_mode") or entry_mode_label(s.source_file),
                    uploaded_by_name=up.get("uploaded_by_name"),
                    submitted_at=s.submitted_at,
                    entered_at=s.entered_at,
                    updated_at=s.updated_at,
                    project_id=s.project_id,
                    project_name=proj.name if proj else None,
                    project_color=proj.color if proj else None,
                ),
            }
        )
    return items


async def serialize_zblims_list(db: AsyncSession, rows: list[ZblimsExtraction]) -> list[dict[str, Any]]:
    log_ids = {e.import_log_id for e in rows if e.import_log_id}
    uploaders = await _load_import_uploaders(db, log_ids)
    items: list[dict[str, Any]] = []
    for e in rows:
        proj = e.project
        up = uploaders.get(e.import_log_id or "", {})
        excel = _excel_fields(e.raw)
        items.append(
            {
                "id": e.id,
                "customer_sample_name": e.customer_sample_name,
                "sample_code": e.sample_code,
                "derivative_code": e.derivative_code,
                "batch_no": e.batch_no,
                "concentration": e.concentration,
                "volume": e.volume,
                "total_ug": e.total_ug,
                "rin": e.rin,
                "ratio_28s_18s": e.ratio_28s_18s,
                "elution_buffer": e.elution_buffer,
                "result_note": e.result_note,
                "link_status": e.link_status,
                "excel_fields": excel,
                **_meta_block(
                    entry_mode=up.get("entry_mode") or "批量上传",
                    uploaded_by_name=up.get("uploaded_by_name"),
                    submitted_at=e.submitted_at,
                    entered_at=e.entered_at,
                    updated_at=e.updated_at,
                    project_id=e.project_id,
                    project_name=proj.name if proj else None,
                    project_color=proj.color if proj else None,
                ),
            }
        )
    return items


async def serialize_dcslims_list(db: AsyncSession, rows: list[DcslimsSequencingRun]) -> list[dict[str, Any]]:
    log_ids = {x.import_log_id for x in rows if x.import_log_id}
    uploaders = await _load_import_uploaders(db, log_ids)
    items: list[dict[str, Any]] = []
    for x in rows:
        proj = x.project
        up = uploaders.get(x.import_log_id or "", {})
        excel = merge_dcs_excel_fields(x.raw, x.delivery_status)
        items.append(
            {
                "id": x.id,
                "run_uid": x.run_uid,
                "sample_name": x.sample_name,
                "run_index": x.run_index,
                "is_retest": x.is_retest,
                "retest_sample_id": x.retest_sample_id,
                "retest_status": x.retest_status,
                "production_sample_id": x.production_sample_id,
                "data_file_name": x.data_file_name,
                "delivery_status": x.delivery_status,
                "library_code": x.library_code,
                "barcode": x.barcode,
                "task_order_no": x.task_order_no,
                "project_code": x.project_code,
                "project_name_bgi": x.project_name,
                "platform": x.platform,
                "seq_type": x.seq_type,
                "q30_percent": x.q30_percent,
                "raw_data_gb": x.raw_data_gb,
                "link_status": x.link_status,
                "excel_fields": excel,
                "delivery_time_missing": extract_dcs_delivery_at(
                    x.raw if isinstance(x.raw, dict) else None
                )
                is None,
                **_meta_block(
                    entry_mode=up.get("entry_mode") or "批量上传",
                    uploaded_by_name=up.get("uploaded_by_name"),
                    submitted_at=x.submitted_at,
                    entered_at=x.entered_at,
                    updated_at=x.updated_at,
                    project_id=x.project_id,
                    project_name=proj.name if proj else None,
                    project_color=proj.color if proj else None,
                ),
            }
        )
    return items


async def serialize_labexp_list(db: AsyncSession, rows: list) -> list[dict[str, Any]]:
    from app.models import LabExperimentRecord

    log_ids = {x.import_log_id for x in rows if x.import_log_id}
    uploaders = await _load_import_uploaders(db, log_ids)
    items: list[dict[str, Any]] = []
    for x in rows:
        if not isinstance(x, LabExperimentRecord):
            continue
        proj = x.project
        up = uploaders.get(x.import_log_id or "", {})
        excel = _excel_fields(x.raw)
        items.append(
            {
                "id": x.id,
                "experiment_type": x.experiment_type,
                "lab_code": x.lab_code,
                "storage_location": x.storage_location,
                "lab_sample_name": x.lab_sample_name,
                "customer_sample_name": x.customer_sample_name,
                "topic": x.topic,
                "pool_type": x.pool_type,
                "sample_source": x.sample_source,
                "sample_type": x.sample_type,
                "library_date": x.library_date,
                "sequencing_mode": x.sequencing_mode,
                "task_order": x.task_order,
                "target_data_gb": x.target_data_gb,
                "notes": x.notes,
                "excel_fields": excel,
                **_meta_block(
                    entry_mode=up.get("entry_mode") or "批量上传",
                    uploaded_by_name=up.get("uploaded_by_name"),
                    submitted_at=x.submitted_at,
                    entered_at=x.entered_at,
                    updated_at=x.updated_at,
                    project_id=x.project_id,
                    project_name=proj.name if proj else None,
                    project_color=proj.color if proj else None,
                ),
            }
        )
    return items
