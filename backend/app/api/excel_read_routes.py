from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.auth import get_current_user
from app.config import settings
from app.importers.registry import detect_import_type, get_parser
from app.models import User
from app.schemas.excel_read_schemas import ColumnInfo, ExcelReadResponse
from app.services.import_service import save_upload

router = APIRouter(prefix="/api/excel", tags=["excel-read"])

NUCLEIC_TEMPLATE = "华大送样表格-模板（核酸）.xlsx"


def _to_read_response(path: Path, result) -> ExcelReadResponse:
    meta = result.meta or {}
    cols_detail = meta.get("columns_detail") or []
    return ExcelReadResponse(
        file_name=path.name,
        sheet_name=result.sheet_name,
        header_row=result.header_row,
        import_type=result.import_type,
        column_count=meta.get("column_count") or len([c for c in result.columns if c]),
        columns=[c for c in result.columns if c],
        columns_detail=[
            ColumnInfo(
                index=d["index"],
                name=d["name"],
                mapped_field=d.get("mapped_field"),
            )
            for d in cols_detail
        ],
        column_mapping=result.column_mapping,
        shipping_meta=meta.get("shipping_meta") or {},
        data_rows=result.rows,
        total_rows=len(result.rows),
    )


@router.get("/read-nucleic-template", response_model=ExcelReadResponse)
async def read_nucleic_template(_user: User = Depends(get_current_user)):
    """读取 /data/LIMS 下的核酸送样模板，返回全部列与数据行。"""
    path = Path(settings.lims_data_dir) / NUCLEIC_TEMPLATE
    if not path.is_file():
        from fastapi import HTTPException
        raise HTTPException(404, f"模板文件不存在: {path}")
    result = get_parser("nucleic").parse(path)
    return _to_read_response(path, result)


@router.post("/read", response_model=ExcelReadResponse)
async def read_excel_upload(
    file: UploadFile = File(...),
    import_type: str | None = Form(None),
    _user: User = Depends(get_current_user),
):
    """上传 Excel，解析并返回每一列信息及全部数据行。"""
    path = await save_upload(file)
    try:
        detected = import_type or detect_import_type(path)
        result = get_parser(detected).parse(path)
        return _to_read_response(path, result)
    finally:
        os.unlink(path)
