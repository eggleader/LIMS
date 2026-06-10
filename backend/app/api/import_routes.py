from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.auth import get_current_user
from app.db import get_db
from app.importers.registry import detect_import_type
from app.models import ImportLog, Sample, User
from app.schemas.import_schemas import (
    ImportCommitResponse,
    ImportPreviewResponse,
    ImportValidateResponse,
    RowValidationError,
)
from app.services.import_service import ImportService, save_upload

router = APIRouter(prefix="/api/import", tags=["import"])


@router.post("/preview", response_model=ImportPreviewResponse)
async def import_preview(
    file: UploadFile = File(...),
    import_type: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        detected = import_type or detect_import_type(path)
        svc = ImportService(db)
        result = svc.parse_file(path, detected)
        return ImportPreviewResponse(
            import_type=result.import_type,
            detected_type=detected,
            file_name=file.filename or path.name,
            sheet_name=result.sheet_name,
            header_row=result.header_row,
            columns=result.columns,
            column_mapping=result.column_mapping,
            preview_rows=result.rows[: settings.import_preview_rows],
            total_rows=len(result.rows),
            meta=result.meta,
        )
    finally:
        os.unlink(path)


@router.post("/validate", response_model=ImportValidateResponse)
async def import_validate(
    file: UploadFile = File(...),
    import_type: str | None = Form(None),
    project_id: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    path = await save_upload(file)
    try:
        detected = import_type or detect_import_type(path)
        svc = ImportService(db)
        result = svc.parse_file(path, detected)
        codes: set[str] = set()
        names: set[str] = set()
        if project_id:
            r = await db.execute(
                select(Sample).where(Sample.project_id == project_id)
            )
            for s in r.scalars().all():
                if s.sample_code:
                    codes.add(s.sample_code)
                names.add(s.sample_name)
        return svc.validate_rows(
            result,
            project_id=project_id,
            existing_sample_codes=codes if project_id else None,
            existing_sample_names=names if project_id else None,
        )
    finally:
        os.unlink(path)


async def _commit_import(
    file: UploadFile,
    import_type: str | None,
    project_id: str | None,
    project_code: str | None,
    project_name: str | None,
    ignore_errors: bool,
    db: AsyncSession,
    user: User,
) -> ImportCommitResponse:
    path = await save_upload(file)
    try:
        detected = import_type or detect_import_type(path)
        svc = ImportService(db)
        result = svc.parse_file(path, detected)
        log = await svc.commit(
            path,
            result,
            project_id=project_id,
            project_code=project_code,
            project_name=project_name,
            ignore_errors=ignore_errors,
            uploaded_by=user.id,
        )
        errors = []
        if log.error_details and "errors" in log.error_details:
            for item in log.error_details["errors"]:
                if "errors" in item:
                    errors.extend(
                        RowValidationError(**e) for e in item["errors"]
                    )
                elif "message" in item:
                    errors.append(
                        RowValidationError(
                            row_index=item.get("row_index", 0),
                            message=item["message"],
                        )
                    )
        return ImportCommitResponse(
            import_log_id=log.id,
            total_rows=log.total_rows,
            success_rows=log.success_rows,
            failed_rows=log.failed_rows,
            errors=errors,
        )
    finally:
        os.unlink(path)


@router.post("/nucleic", response_model=ImportCommitResponse)
async def import_nucleic(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    project_code: str | None = Form(None),
    project_name: str | None = Form(None),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _commit_import(
        file, "nucleic", project_id, project_code, project_name, ignore_errors, db, user
    )


@router.post("/samples", response_model=ImportCommitResponse)
async def import_samples(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    project_code: str | None = Form(None),
    project_name: str | None = Form(None),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _commit_import(
        file, "sample", project_id, project_code, project_name, ignore_errors, db, user
    )


@router.post("/extractions", response_model=ImportCommitResponse)
async def import_extractions(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    project_code: str | None = Form(None),
    project_name: str | None = Form(None),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _commit_import(
        file, "extraction", project_id, project_code, project_name, ignore_errors, db, user
    )


@router.post("/sequencing", response_model=ImportCommitResponse)
async def import_sequencing(
    file: UploadFile = File(...),
    project_id: str | None = Form(None),
    project_code: str | None = Form(None),
    project_name: str | None = Form(None),
    ignore_errors: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _commit_import(
        file, "sequencing", project_id, project_code, project_name, ignore_errors, db, user
    )


@router.get("/logs")
async def import_logs(
    db: AsyncSession = Depends(get_db),
    limit: int = 50,
    _user: User = Depends(get_current_user),
):
    r = await db.execute(
        select(ImportLog).order_by(ImportLog.created_at.desc()).limit(limit)
    )
    logs = r.scalars().all()
    return [
        {
            "id": log.id,
            "import_type": log.import_type,
            "file_name": log.file_name,
            "project_id": log.project_id,
            "total_rows": log.total_rows,
            "success_rows": log.success_rows,
            "failed_rows": log.failed_rows,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]

