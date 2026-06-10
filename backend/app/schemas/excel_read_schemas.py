from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ColumnInfo(BaseModel):
    index: int
    name: str
    mapped_field: str | None = None


class ExcelReadResponse(BaseModel):
    file_name: str
    sheet_name: str
    header_row: int
    import_type: str
    column_count: int
    columns: list[str]
    columns_detail: list[ColumnInfo] = Field(default_factory=list)
    column_mapping: dict[str, str] = Field(default_factory=dict)
    shipping_meta: dict[str, Any] = Field(default_factory=dict)
    data_rows: list[dict[str, Any]]
    total_rows: int
    meta: dict[str, Any] = Field(default_factory=dict)
