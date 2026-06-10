from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ImportPreviewResponse(BaseModel):
    import_type: str
    detected_type: str
    file_name: str
    sheet_name: str
    header_row: int
    columns: list[str]
    column_mapping: dict[str, str]
    preview_rows: list[dict[str, Any]]
    total_rows: int
    meta: dict[str, Any] = Field(default_factory=dict)


class RowValidationError(BaseModel):
    row_index: int
    field: str | None = None
    message: str
    link_error: bool = False


class ImportValidateResponse(BaseModel):
    import_type: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    errors: list[RowValidationError]
    preview_valid: list[dict[str, Any]] = Field(default_factory=list)


class ImportCommitRequest(BaseModel):
    project_id: str | None = None
    project_code: str | None = None
    project_name: str | None = None
    ignore_errors: bool = False
    column_mapping: dict[str, str] | None = None


class ImportCommitResponse(BaseModel):
    import_log_id: str
    total_rows: int
    success_rows: int
    failed_rows: int
    errors: list[RowValidationError]
