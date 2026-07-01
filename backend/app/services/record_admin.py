"""管理员：业务记录修改与删除。"""

from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrmsSample, DcslimsSequencingRun, LabExperimentRecord, ZblimsExtraction
from app.schemas.record_admin import BrmsRecordUpdate, DcslimsRecordUpdate, ZblimsRecordUpdate
from app.services.module_services import BrmsService
from app.services.dcs_record_sync import sync_dcs_raw_delivery_status
from app.services.record_change_log import log_record_change

FIELD_LABELS = {
    "sample_kind": "类型",
    "host_species": "物种",
    "tissue_type": "组织",
    "collection_date": "采集时间",
    "volume": "体积",
    "region": "地区",
    "habitat": "生境",
    "concentration": "浓度",
    "rin": "RIN",
    "status": "状态",
    "notes": "备注",
    "project_id": "归属项目",
}


async def update_brms(
    db: AsyncSession,
    record_id: str,
    body: BrmsRecordUpdate,
    actor_id: str | None = None,
) -> BrmsSample:
    r = await db.execute(select(BrmsSample).where(BrmsSample.id == record_id))
    sample = r.scalar_one_or_none()
    if not sample:
        raise HTTPException(404, "记录不存在")
    data = body.model_dump(exclude_unset=True)
    if "sample_name" in data:
        name = str(data["sample_name"]).strip()
        if not name:
            raise HTTPException(400, "样本名称不能为空")
        existing = await BrmsService().find_by_name(db, name)
        if existing and existing.id != sample.id:
            raise HTTPException(409, f"样本名称已存在: {name}")
        sample.sample_name = name
        data.pop("sample_name")
    changes: dict = {}
    for key, val in data.items():
        old = getattr(sample, key, None)
        if old != val:
            changes[key] = {"from": old, "to": val}
        setattr(sample, key, val)
    if body.is_mixed_pool is True:
        sample.exclude_from_stats = True
    elif body.is_mixed_pool is False and body.exclude_from_stats is None:
        pass
    sample.updated_at = datetime.utcnow()
    if changes:
        labels = [FIELD_LABELS.get(k, k) for k in changes]
        await log_record_change(
            db,
            module="BRMS",
            record_id=sample.id,
            sample_name=sample.sample_name,
            user_id=actor_id,
            action="update",
            summary=f"修改字段：{', '.join(labels)}",
            detail={"changes": changes},
        )
    await db.flush()
    return sample


async def delete_brms(db: AsyncSession, record_id: str, actor_id: str | None = None) -> None:
    sample = await db.get(BrmsSample, record_id)
    if not sample:
        raise HTTPException(404, "记录不存在")
    await log_record_change(
        db,
        module="BRMS",
        record_id=sample.id,
        sample_name=sample.sample_name,
        user_id=actor_id,
        action="delete",
        summary="删除样本记录",
    )
    await db.delete(sample)


async def update_zblims(
    db: AsyncSession, record_id: str, body: ZblimsRecordUpdate, actor_id: str | None = None
) -> ZblimsExtraction:
    r = await db.execute(select(ZblimsExtraction).where(ZblimsExtraction.id == record_id))
    ext = r.scalar_one_or_none()
    if not ext:
        raise HTTPException(404, "记录不存在")
    data = body.model_dump(exclude_unset=True)
    if "derivative_code" in data and data["derivative_code"]:
        code = str(data["derivative_code"]).strip()
        dup = await db.execute(
            select(ZblimsExtraction).where(
                ZblimsExtraction.derivative_code == code,
                ZblimsExtraction.id != record_id,
                ZblimsExtraction.customer_sample_name == ext.customer_sample_name,
            )
        )
        if dup.scalar_one_or_none():
            raise HTTPException(
                409,
                f"相同客户样本与衍生物编号已存在: {ext.customer_sample_name} / {code}",
            )
        ext.derivative_code = code
        data.pop("derivative_code")
    if "customer_sample_name" in data and data["customer_sample_name"]:
        ext.customer_sample_name = str(data["customer_sample_name"]).strip()
        data.pop("customer_sample_name")
    changes: dict = {}
    for key, val in data.items():
        old = getattr(ext, key, None)
        if old != val:
            changes[key] = {"from": old, "to": val}
        setattr(ext, key, val)
    ext.updated_at = datetime.utcnow()
    if changes:
        await log_record_change(
            db,
            module="ZBLIMS",
            record_id=ext.id,
            sample_name=ext.customer_sample_name,
            user_id=actor_id,
            action="update",
            summary="修改提取质检记录",
            detail={"changes": changes},
        )
    await db.flush()
    return ext


async def delete_zblims(db: AsyncSession, record_id: str, actor_id: str | None = None) -> None:
    ext = await db.get(ZblimsExtraction, record_id)
    if not ext:
        raise HTTPException(404, "记录不存在")
    await log_record_change(
        db,
        module="ZBLIMS",
        record_id=ext.id,
        sample_name=ext.customer_sample_name,
        user_id=actor_id,
        action="delete",
        summary="删除提取质检记录",
    )
    await db.delete(ext)


async def update_dcslims(
    db: AsyncSession, record_id: str, body: DcslimsRecordUpdate, actor_id: str | None = None
) -> DcslimsSequencingRun:
    r = await db.execute(select(DcslimsSequencingRun).where(DcslimsSequencingRun.id == record_id))
    run = r.scalar_one_or_none()
    if not run:
        raise HTTPException(404, "记录不存在")
    data = body.model_dump(exclude_unset=True)
    applied = body.model_dump(exclude_unset=True)
    if "sample_name" in data and data["sample_name"]:
        run.sample_name = str(data["sample_name"]).strip()
        data.pop("sample_name")
    changes: dict = {}
    for key, val in data.items():
        old = getattr(run, key, None)
        if old != val:
            changes[key] = {"from": old, "to": val}
        setattr(run, key, val)
    if "is_retest" not in applied and (
        "retest_sample_id" in applied or "retest_status" in applied
    ):
        run.is_retest = bool(
            run.retest_sample_id
            or (run.retest_status and str(run.retest_status).strip() not in ("", "不需加测"))
        )
    run.updated_at = datetime.utcnow()
    if "delivery_status" in applied:
        sync_dcs_raw_delivery_status(run)
    if changes:
        await log_record_change(
            db,
            module="DCSLIMS",
            record_id=run.id,
            sample_name=run.sample_name,
            user_id=actor_id,
            action="update",
            summary="修改测序记录",
            detail={"changes": changes},
        )
    await db.flush()
    return run


async def delete_dcslims(db: AsyncSession, record_id: str, actor_id: str | None = None) -> None:
    run = await db.get(DcslimsSequencingRun, record_id)
    if not run:
        raise HTTPException(404, "记录不存在")
    await log_record_change(
        db,
        module="DCSLIMS",
        record_id=run.id,
        sample_name=run.sample_name,
        user_id=actor_id,
        action="delete",
        summary="删除测序记录",
    )
    await db.delete(run)


async def delete_labexp(db: AsyncSession, record_id: str, actor_id: str | None = None) -> None:
    rec = await db.get(LabExperimentRecord, record_id)
    if not rec:
        raise HTTPException(404, "记录不存在")
    await log_record_change(
        db,
        module="LABEXP",
        record_id=rec.id,
        sample_name=rec.customer_sample_name,
        user_id=actor_id,
        action="delete",
        summary="删除实验管理记录",
    )
    await db.delete(rec)


def _batch_result(updated_or_deleted: int, errors: list[dict]) -> dict:
    return {
        "success": updated_or_deleted,
        "failed": len(errors),
        "errors": errors,
    }


async def batch_delete_brms(db: AsyncSession, ids: list[str], actor_id: str | None = None) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await delete_brms(db, rid, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_delete_zblims(db: AsyncSession, ids: list[str], actor_id: str | None = None) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await delete_zblims(db, rid, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_delete_dcslims(db: AsyncSession, ids: list[str], actor_id: str | None = None) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await delete_dcslims(db, rid, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_delete_labexp(db: AsyncSession, ids: list[str], actor_id: str | None = None) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await delete_labexp(db, rid, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_update_brms(
    db: AsyncSession, ids: list[str], body: BrmsRecordUpdate, actor_id: str | None = None
) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await update_brms(db, rid, body, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_update_zblims(
    db: AsyncSession, ids: list[str], body: ZblimsRecordUpdate, actor_id: str | None = None
) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await update_zblims(db, rid, body, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)


async def batch_update_dcslims(
    db: AsyncSession, ids: list[str], body: DcslimsRecordUpdate, actor_id: str | None = None
) -> dict:
    ok, errors = 0, []
    for rid in ids:
        try:
            await update_dcslims(db, rid, body, actor_id)
            ok += 1
        except HTTPException as exc:
            errors.append({"id": rid, "message": str(exc.detail)})
    return _batch_result(ok, errors)
