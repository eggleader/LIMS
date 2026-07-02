from __future__ import annotations

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api._excel_helper import to_excel_read_response
from app.api.deps import ensure_project_import, ensure_records_permission, filter_stmt_by_projects, get_allowed_project_ids
from app.auth import get_current_user
from app.config import settings
from app.db import get_db
from app.models import BrmsSample, User
from app.schemas.excel_read_schemas import ExcelReadResponse
from app.schemas.module_import import ImportCommitRequest, ImportCommitResponse, ImportPreviewResponse
from app.schemas.record_admin import BatchIdsRequest, BatchUpdateRequest, BrmsRecordUpdate
from app.services.record_admin import (
    batch_delete_brms,
    batch_update_brms,
    delete_brms,
    update_brms,
)
from app.utils.upload import save_upload
from app.api.record_export import RecordsExportRequest, export_by_query_response, export_records_response
from app.services.import_flow import ImportFlowService
from app.services.module_services import BrmsService
from app.schemas.record_list import RecordExportQuery, RecordListQuery
from app.services.record_list_service import (
    _parse_filters,
    brms_excel_column_keys,
    brms_record_ids,
    facet_brms,
    list_brms,
)
from app.services.record_presenter import serialize_brms_list

router = APIRouter(prefix="/api/brms", tags=["BRMS"])
flow = ImportFlowService()


@router.get("/records")
async def list_records(
    q: str | None = None,
    kind: str | None = None,
    project_id: str | None = None,
    year: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str | None = None,
    sort_order: str = "desc",
    filters: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    query = RecordListQuery(
        q=q,
        kind=kind,
        project_id=project_id,
        year=year,
        page=page,
        page_size=min(page_size, 200),
        sort_by=sort_by,
        sort_order=sort_order if sort_order in ("asc", "desc") else "desc",
        filters=_parse_filters(filters),
    )
    return await list_brms(db, allowed_ids, query)


@router.get("/records/excel-columns")
async def records_excel_columns(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return {"columns": await brms_excel_column_keys(db, allowed_ids)}


@router.get("/records/facets")
async def records_facets(
    field: str,
    q: str | None = None,
    limit: int = 40,
    filters: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    values = await facet_brms(
        db, allowed_ids, field, q, min(limit, 80), _parse_filters(filters)
    )
    return {"field": field, "values": values}


@router.get("/records/ids")
async def records_ids(
    q: str | None = None,
    kind: str | None = None,
    project_id: str | None = None,
    filters: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    query = RecordListQuery(
        q=q,
        kind=kind,
        project_id=project_id,
        filters=_parse_filters(filters),
        page=1,
        page_size=1,
    )
    ids = await brms_record_ids(db, allowed_ids, query)
    return {"total": len(ids), "ids": ids}


@router.post("/records/export-query")
async def export_records_query(
    body: RecordExportQuery,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    body.module = "BRMS"
    return await export_by_query_response(db, allowed_ids, body, list_brms)


@router.get("/samples")
async def list_brms_samples(
    q: str | None = None,
    kind: str | None = None,
    page: int = 1,
    page_size: int = 50,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return await list_records(
        q, kind, None, page, page_size, None, "desc", None, db, user, allowed_ids
    )


@router.post("/records/batch-delete")
async def batch_remove(
    body: BatchIdsRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "brms", body.ids, "delete")
    result = await batch_delete_brms(db, body.ids, user.id)
    await db.commit()
    return result


@router.post("/records/batch-update")
async def batch_patch(
    body: BatchUpdateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "brms", body.ids, "edit")
    patch = BrmsRecordUpdate.model_validate({k: v for k, v in body.patch.items() if v is not None and v != ""})
    if not patch.model_dump(exclude_unset=True):
        raise HTTPException(400, "请提供要修改的字段")
    result = await batch_update_brms(db, body.ids, patch, user.id)
    await db.commit()
    return result


@router.patch("/records/{record_id}")
async def patch_record(
    record_id: str,
    body: BrmsRecordUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "brms", [record_id], "edit")
    s = await update_brms(db, record_id, body, user.id)
    await db.commit()
    r = await db.execute(
        select(BrmsSample).where(BrmsSample.id == s.id).options(joinedload(BrmsSample.project))
    )
    items = await serialize_brms_list(db, [r.scalar_one()])
    return items[0]


@router.delete("/records/{record_id}")
async def remove_record(
    record_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "brms", [record_id], "delete")
    await delete_brms(db, record_id, user.id)
    await db.commit()
    return {"ok": True, "id": record_id}


@router.post("/records", response_model=dict)
async def manual_record(
    body: dict,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_project_import(db, user, body.get("project_id"), body.get("project_name"))
    s = await flow.manual_brms(
        db,
        body,
        body.get("project_id"),
        body.get("project_name"),
        body.get("submitted_at"),
        user.id,
    )
    await db.commit()
    items = await serialize_brms_list(db, [s])
    return items[0]


@router.post("/records/export")
async def export_records(
    body: RecordsExportRequest,
    _user: User = Depends(get_current_user),
):
    body.module = "BRMS"
    return export_records_response(body)


@router.post("/excel/read", response_model=ExcelReadResponse)
async def brms_read_excel(file: UploadFile = File(...), _user: User = Depends(get_current_user)):
    path = await save_upload(file)
    try:
        return to_excel_read_response(path, BrmsService().parse_file(path))
    finally:
        os.unlink(path)


@router.post("/import/preview", response_model=ImportPreviewResponse)
async def import_preview(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        from app.services.mixed_pool_import import (
            detect_mixed_pool_workbook,
            parse_mixed_pool_rows,
            preview_mixed_pools,
        )

        if detect_mixed_pool_workbook(path):
            rows = parse_mixed_pool_rows(path)
            data = await preview_mixed_pools(db, rows)
            data["file_name"] = file.filename or path.name
            data["meta"] = {"import_type": "mixed_pool"}
            return ImportPreviewResponse(**data)
        data = await flow.preview_brms(db, path, None, None)
        return ImportPreviewResponse(**data)
    finally:
        os.unlink(path)


@router.post("/import/preview-manual", response_model=ImportPreviewResponse)
async def preview_manual(
    body: ImportCommitRequest,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    data = await flow.preview_brms(
        db, None, body.rows, body.file_name, body.column_mapping or None
    )
    return ImportPreviewResponse(**data)


@router.post("/import/commit", response_model=ImportCommitResponse)
async def import_commit(
    body: ImportCommitRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if body.meta and body.meta.get("import_type") == "mixed_pool":
        from app.services.mixed_pool_import import commit_mixed_pools

        result = await commit_mixed_pools(db, body.rows or [], user.id)
        await db.commit()
        return ImportCommitResponse(
            import_log_id="mixed",
            module="BRMS",
            total_rows=result["total_rows"],
            success_rows=result["success_rows"],
            failed_rows=result["failed_rows"],
        )
    await ensure_project_import(db, user, body.project_id, body.project_name)
    try:
        log = await flow.commit_brms(
            db,
            body.rows,
            user.id,
            body.ignore_errors,
            body.file_name,
            body.meta,
            body.project_id,
            body.project_name,
            body.submitted_at,
            body.preview_id,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ed = log.error_details or {}
    return ImportCommitResponse(
        import_log_id=log.id,
        module="BRMS",
        total_rows=log.total_rows,
        success_rows=log.success_rows,
        failed_rows=log.failed_rows,
        errors=ed.get("errors", []),
        skipped_identical=ed.get("skipped_identical", 0),
        skipped_conflict=ed.get("skipped_conflict", 0),
    )


@router.post("/import")
async def brms_import(
    file: UploadFile = File(...),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        preview = await flow.preview_brms(db, path, None, None)
        meta = preview.get("meta") or {}
        log = await flow.commit_brms(
            db,
            preview["rows"],
            user.id,
            ignore_errors,
            path.name,
            meta,
            None,
            "厦大候鸟项目",
            meta.get("submitted_at"),
        )
        return {
            "import_log_id": log.id,
            "module": "BRMS",
            "total_rows": log.total_rows,
            "success_rows": log.success_rows,
            "failed_rows": log.failed_rows,
        }
    finally:
        os.unlink(path)


@router.post("/mixed-pools/import/preview")
async def mixed_pools_preview(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        from app.services.mixed_pool_import import parse_mixed_pool_rows, preview_mixed_pools

        rows = parse_mixed_pool_rows(path)
        return await preview_mixed_pools(db, rows)
    finally:
        os.unlink(path)


@router.post("/mixed-pools/import/commit")
async def mixed_pools_commit(
    body: ImportCommitRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.services.mixed_pool_import import commit_mixed_pools

    result = await commit_mixed_pools(db, body.rows or [], user.id)
    await db.commit()
    return ImportCommitResponse(
        import_log_id="mixed",
        module="BRMS",
        success_rows=result["success_rows"],
        failed_rows=result["failed_rows"],
        total_rows=result["total_rows"],
    )
