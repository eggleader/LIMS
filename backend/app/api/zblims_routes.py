from __future__ import annotations

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.api._excel_helper import to_excel_read_response
from app.api.deps import ensure_project_import, ensure_records_permission, filter_stmt_by_projects, get_allowed_project_ids
from app.auth import get_current_user
from app.db import get_db
from app.models import User, ZblimsExtraction
from app.schemas.excel_read_schemas import ExcelReadResponse
from app.schemas.module_import import ImportCommitRequest, ImportCommitResponse, ImportPreviewResponse
from app.schemas.record_admin import BatchIdsRequest, BatchUpdateRequest, ZblimsRecordUpdate
from app.services.record_admin import (
    batch_delete_zblims,
    batch_update_zblims,
    delete_zblims,
    update_zblims,
)
from app.utils.upload import save_upload
from app.api.record_export import RecordsExportRequest, export_by_query_response, export_records_response
from app.schemas.record_list import RecordExportQuery, RecordListQuery
from app.services.import_flow import ImportFlowService
from app.services.module_services import ZblimsService
from app.services.record_presenter import serialize_zblims_list
from app.services.record_list_service import (
    _parse_filters,
    facet_zblims,
    list_zblims,
    zblims_excel_column_keys,
)

router = APIRouter(prefix="/api/zblims", tags=["ZBLIMS"])
flow = ImportFlowService()


@router.get("/records")
async def list_records(
    sample_name: str | None = None,
    q: str | None = None,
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
        sample_name=sample_name,
        q=q,
        project_id=project_id,
        year=year,
        page=page,
        page_size=min(page_size, 200),
        sort_by=sort_by,
        sort_order=sort_order if sort_order in ("asc", "desc") else "desc",
        filters=_parse_filters(filters),
    )
    return await list_zblims(db, allowed_ids, query)


@router.get("/records/excel-columns")
async def records_excel_columns(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return {"columns": await zblims_excel_column_keys(db, allowed_ids)}


@router.get("/records/facets")
async def records_facets(
    field: str,
    q: str | None = None,
    sample_name: str | None = None,
    limit: int = 40,
    filters: str | None = None,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    values = await facet_zblims(
        db, allowed_ids, field, q, min(limit, 80), _parse_filters(filters), sample_name
    )
    return {"field": field, "values": values}


@router.post("/records/export-query")
async def export_records_query(
    body: RecordExportQuery,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    body.module = "ZBLIMS"
    return await export_by_query_response(db, allowed_ids, body, list_zblims)


@router.get("/extractions")
async def list_extractions(
    sample_name: str | None = None,
    page: int = 1,
    page_size: int = 50,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return await list_records(
        sample_name, None, None, page, page_size, None, "desc", None, db, user, allowed_ids
    )


@router.post("/records/batch-delete")
async def batch_remove(
    body: BatchIdsRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "zblims", body.ids, "delete")
    result = await batch_delete_zblims(db, body.ids, user.id)
    await db.commit()
    return result


@router.post("/records/batch-update")
async def batch_patch(
    body: BatchUpdateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "zblims", body.ids, "edit")
    patch = ZblimsRecordUpdate.model_validate({k: v for k, v in body.patch.items() if v is not None and v != ""})
    if not patch.model_dump(exclude_unset=True):
        raise HTTPException(400, "请提供要修改的字段")
    result = await batch_update_zblims(db, body.ids, patch, user.id)
    await db.commit()
    return result


@router.patch("/records/{record_id}")
async def patch_record(
    record_id: str,
    body: ZblimsRecordUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "zblims", [record_id], "edit")
    e = await update_zblims(db, record_id, body, user.id)
    await db.commit()
    r = await db.execute(
        select(ZblimsExtraction)
        .where(ZblimsExtraction.id == e.id)
        .options(joinedload(ZblimsExtraction.project))
    )
    items = await serialize_zblims_list(db, [r.scalar_one()])
    return items[0]


@router.post("/records/export")
async def export_records(
    body: RecordsExportRequest,
    _user: User = Depends(get_current_user),
):
    body.module = "ZBLIMS"
    return export_records_response(body)


@router.delete("/records/{record_id}")
async def remove_record(
    record_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "zblims", [record_id], "delete")
    await delete_zblims(db, record_id, user.id)
    await db.commit()
    return {"ok": True, "id": record_id}


@router.post("/excel/read", response_model=ExcelReadResponse)
async def zblims_read_excel(file: UploadFile = File(...), _user: User = Depends(get_current_user)):
    path = await save_upload(file)
    try:
        return to_excel_read_response(path, ZblimsService().parse_file(path))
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
        data = await flow.preview_zblims(db, path, None, None)
        return ImportPreviewResponse(**data)
    finally:
        os.unlink(path)


@router.post("/import/preview-manual", response_model=ImportPreviewResponse)
async def preview_manual(body: ImportCommitRequest, db: AsyncSession = Depends(get_db), _user: User = Depends(get_current_user)):
    data = await flow.preview_zblims(db, None, body.rows, body.file_name)
    return ImportPreviewResponse(**data)


@router.post("/import/commit", response_model=ImportCommitResponse)
async def import_commit(body: ImportCommitRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await ensure_project_import(db, user, body.project_id, body.project_name)
    try:
        log = await flow.commit_zblims(
            db,
            body.rows,
            user.id,
            body.ignore_errors,
            file_name=body.file_name,
            project_id=body.project_id,
            project_name=body.project_name,
            submitted_at_raw=body.submitted_at,
            meta=body.meta,
            preview_id=body.preview_id,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    ed = log.error_details or {}
    return ImportCommitResponse(
        import_log_id=log.id,
        module="ZBLIMS",
        total_rows=log.total_rows,
        success_rows=log.success_rows,
        failed_rows=log.failed_rows,
        errors=ed.get("errors", []),
        skipped_identical=ed.get("skipped_identical", 0),
        skipped_conflict=ed.get("skipped_conflict", 0),
    )


@router.post("/import")
async def zblims_import(
    file: UploadFile = File(...),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        preview = await flow.preview_zblims(db, path, None, None)
        meta = preview.get("meta") or {}
        log = await flow.commit_zblims(
            db,
            preview["rows"],
            user.id,
            ignore_errors,
            path.name,
            None,
            "厦大候鸟项目",
            meta.get("submitted_at"),
            meta,
        )
        return {"import_log_id": log.id, "success_rows": log.success_rows, "failed_rows": log.failed_rows}
    finally:
        os.unlink(path)
