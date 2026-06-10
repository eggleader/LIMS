from __future__ import annotations

from pathlib import Path

from app.schemas.excel_read_schemas import ColumnInfo, ExcelReadResponse


def to_excel_read_response(path: Path, result) -> ExcelReadResponse:
    meta = result.meta or {}
    cols_detail = meta.get("columns_detail") or []
    if not cols_detail:
        cols_detail = [
            {"index": i + 1, "name": h, "mapped_field": result.column_mapping.get(h)}
            for i, h in enumerate(result.columns)
            if h
        ]
    return ExcelReadResponse(
        file_name=path.name,
        sheet_name=result.sheet_name,
        header_row=result.header_row,
        import_type=result.import_type,
        column_count=meta.get("column_count") or len([c for c in result.columns if c]),
        columns=[c for c in result.columns if c],
        columns_detail=[
            ColumnInfo(index=d["index"], name=d["name"], mapped_field=d.get("mapped_field"))
            for d in cols_detail
        ],
        column_mapping=result.column_mapping,
        shipping_meta=meta.get("shipping_meta") or {},
        data_rows=result.rows,
        total_rows=len(result.rows),
        meta=meta,
    )
