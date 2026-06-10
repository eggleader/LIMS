from __future__ import annotations

from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook

from app.services.submitted_at_util import normalize_collection_date


def cell_value(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float)) and float(v) > 10000:
        norm = normalize_collection_date(v)
        if norm:
            return norm
    if isinstance(v, str):
        return v.strip()
    return v


def row_to_dict(headers: list[str], values: tuple[Any, ...]) -> dict[str, Any] | None:
    data: dict[str, Any] = {}
    for i, h in enumerate(headers):
        if not h:
            continue
        key = str(h).strip()
        val = cell_value(values[i]) if i < len(values) else None
        if val == "":
            val = None
        data[key] = val
    if not any(v is not None for v in data.values()):
        return None
    return data


def load_sheet_rows(
    path: str | Path,
    sheet_name: str | None = None,
    header_row: int = 1,
    skip_prefixes: tuple[str, ...] = ("注：",),
) -> tuple[str, list[str], list[dict[str, Any]]]:
    wb = load_workbook(path, data_only=True)
    try:
        if sheet_name and sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb[wb.sheetnames[0]]
        used_name = ws.title
        headers: list[str] = []
        rows: list[dict[str, Any]] = []
        for idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if idx < header_row:
                continue
            if idx == header_row:
                headers = [str(c).strip() if c is not None else "" for c in row]
                continue
            first = row[0] if row else None
            if first is not None and isinstance(first, str):
                if any(first.startswith(p) for p in skip_prefixes):
                    continue
            parsed = row_to_dict(headers, row)
            if parsed:
                rows.append(parsed)
        return used_name, headers, rows
    finally:
        wb.close()
