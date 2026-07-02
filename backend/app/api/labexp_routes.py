from __future__ import annotations

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api._excel_helper import to_excel_read_response
from app.api.deps import ensure_records_permission, get_allowed_project_ids
from app.auth import get_current_user
from app.db import get_db
from app.models import User
from app.schemas.excel_read_schemas import ExcelReadResponse
from app.schemas.module_import import ImportCommitRequest, ImportCommitResponse, ImportPreviewResponse
from app.schemas.record_admin import BatchIdsRequest
from app.schemas.record_list import RecordListQuery
from app.services.import_flow import ImportFlowService
from app.services.lab_experiment_list import labexp_excel_column_keys, list_labexp
from app.services.lab_experiment_service import LabExperimentService
from app.services.record_admin import batch_delete_labexp, delete_labexp
from app.utils.upload import save_upload

router = APIRouter(prefix="/api/labexp", tags=["LABEXP"])
flow = ImportFlowService()


@router.get("/records")
async def list_records(
    q: str | None = None,
    project_id: str | None = None,
    year: int | None = None,
    page: int = 1,
    page_size: int = 50,
    sort_by: str | None = None,
    sort_order: str = "desc",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    query = RecordListQuery(
        q=q,
        project_id=project_id,
        year=year,
        page=page,
        page_size=min(page_size, 200),
        sort_by=sort_by,
        sort_order=sort_order if sort_order in ("asc", "desc") else "desc",
    )
    return await list_labexp(db, allowed_ids, query)


@router.get("/records/excel-columns")
async def records_excel_columns(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
    allowed_ids: list[str] | None = Depends(get_allowed_project_ids),
):
    return {"columns": await labexp_excel_column_keys(db, allowed_ids)}


@router.post("/records/batch-delete")
async def batch_remove(
    body: BatchIdsRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "labexp", body.ids, "delete")
    result = await batch_delete_labexp(db, body.ids, user.id)
    await db.commit()
    return result


@router.delete("/records/{record_id}")
async def remove_record(
    record_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await ensure_records_permission(db, user, "labexp", [record_id], "delete")
    await delete_labexp(db, record_id, user.id)
    await db.commit()
    return {"ok": True, "id": record_id}


@router.post("/excel/read", response_model=ExcelReadResponse)
async def excel_read(
    file: UploadFile = File(...),
    _user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        parsed = LabExperimentService().importer.parse(path)
        return to_excel_read_response(parsed, path.name)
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
        return await flow.preview_labexp(db, path, file.filename)
    finally:
        os.unlink(path)


@router.post("/import/commit", response_model=ImportCommitResponse)
async def import_commit(
    body: ImportCommitRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        log = await flow.commit_labexp(
            db,
            body.rows or [],
            user.id,
            body.ignore_errors,
            body.file_name,
            project_id=body.project_id,
            project_name=body.project_name,
            submitted_at_raw=body.submitted_at,
            meta=body.meta,
            preview_id=body.preview_id,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    await db.commit()
    ed = log.error_details or {}
    return ImportCommitResponse(
        import_log_id=log.id,
        module="LABEXP",
        total_rows=log.total_rows,
        success_rows=log.success_rows,
        failed_rows=log.failed_rows,
        errors=ed.get("errors", []),
        skipped_identical=ed.get("skipped_identical", 0),
        skipped_conflict=ed.get("skipped_conflict", 0),
    )
