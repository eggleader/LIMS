"""表格导出 Excel。"""

from __future__ import annotations

import io
from typing import Any

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from pydantic import BaseModel, Field

from app.schemas.record_list import RecordExportQuery


class ExportColumn(BaseModel):
    prop: str
    label: str


class RecordsExportRequest(BaseModel):
    module: str
    columns: list[ExportColumn] = Field(min_length=1)
    rows: list[dict[str, Any]] = Field(min_length=1)


def cell_value(row: dict[str, Any], prop: str) -> Any:
    if prop.startswith("excel:"):
        key = prop[6:]
        excel = row.get("excel_fields") or {}
        return excel.get(key)
    return row.get(prop)


def build_xlsx_bytes(columns: list[ExportColumn], rows: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "export"
    ws.append([c.label for c in columns])
    for row in rows:
        line = []
        for c in columns:
            v = cell_value(row, c.prop)
            if v is None:
                line.append("")
            elif isinstance(v, bool):
                line.append("是" if v else "否")
            else:
                line.append(v)
        ws.append(line)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def export_by_query_response(db, allowed_ids, body: RecordExportQuery, list_fn):
    """按全库筛选条件流式导出（分批查询）。"""
    from app.schemas.record_list import RecordListQuery

    mod = body.module.upper()
    if mod not in ("BRMS", "ZBLIMS", "DCSLIMS"):
        raise HTTPException(400, "不支持的模块")

    columns = [ExportColumn(prop=c["prop"], label=c["label"]) for c in body.columns]
    all_rows: list[dict] = []

    page_size = 500
    max_pages = (body.max_rows + page_size - 1) // page_size
    filters = dict(body.filters)
    if body.ids:
        filters = {**filters, "id": body.ids}
    q_base = RecordListQuery(
        q=body.q,
        sample_name=body.sample_name,
        kind=body.kind,
        project_id=body.project_id,
        sort_by=body.sort_by,
        sort_order=body.sort_order,
        filters=filters,
        page_size=page_size,
    )
    for page in range(1, max_pages + 1):
        q_base.page = page
        data = await list_fn(db, allowed_ids, q_base)
        all_rows.extend(data["items"])
        if len(all_rows) >= body.max_rows or len(data["items"]) < page_size:
            break
    all_rows = all_rows[: body.max_rows]

    if not all_rows:
        raise HTTPException(400, "没有可导出的记录")

    data = build_xlsx_bytes(columns, all_rows)
    fname = f"{mod.lower()}_export.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


def export_records_response(body: RecordsExportRequest) -> StreamingResponse:
    mod = body.module.upper()
    if mod not in ("BRMS", "ZBLIMS", "DCSLIMS"):
        raise HTTPException(400, "不支持的模块")
    data = build_xlsx_bytes(body.columns, body.rows)
    fname = f"{mod.lower()}_export.xlsx"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
