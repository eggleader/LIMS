"""Parse BGI 送样表表头区域（第 1–3 行）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.importers.excel_utils import cell_value


def _row_cells(row: tuple) -> list[dict[str, Any]]:
    out = []
    for i, v in enumerate(row):
        if v is not None and str(v).strip() != "":
            out.append({"col": i + 1, "value": cell_value(v)})
    return out


def parse_bgi_shipping_meta(path: str | Path, sheet_name: str) -> dict[str, Any]:
    wb = load_workbook(path, data_only=True)
    try:
        ws = wb[sheet_name]
        rows_meta = {}
        for row_idx in (1, 2, 3):
            row = next(ws.iter_rows(min_row=row_idx, max_row=row_idx, values_only=True))
            rows_meta[f"row{row_idx}"] = _row_cells(row)
        title = None
        if rows_meta.get("row1"):
            title = rows_meta["row1"][0]["value"]
        return {"sheet_title": title, "header_rows": rows_meta}
    finally:
        wb.close()
