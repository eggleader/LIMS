from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ImportPreviewResponse(BaseModel):
    module: str
    file_name: str | None = None
    columns: list[str] = Field(default_factory=list)
    column_mapping: dict[str, str] = Field(default_factory=dict)
    meta: dict[str, Any] = Field(default_factory=dict)
    rows: list[dict[str, Any]]
    total_rows: int
    valid_rows: int
    duplicate_summary: dict[str, int] | None = None
    import_plan: dict[str, Any] | None = None
    preview_id: str | None = None
    truncated: bool = False
    preview_ui_limit: int | None = None
    actionable_row_count: int | None = None
    display_row_count: int | None = None
    skipped_identical_preview: int | None = None
    skipped_not_in_brms: int | None = None
    display_scope: str | None = None


class ImportCommitRequest(BaseModel):
    rows: list[dict[str, Any]] = Field(default_factory=list)
    preview_id: str | None = None
    ignore_errors: bool = False
    file_name: str | None = None
    column_mapping: dict[str, str] = Field(default_factory=dict)
    meta: dict[str, Any] = Field(default_factory=dict)
    project_id: str | None = None
    project_name: str | None = None
    submitted_at: str | None = None  # ISO 日期/时间，送样时间（本批次）


class ImportCommitResponse(BaseModel):
    import_log_id: str
    module: str
    total_rows: int
    success_rows: int
    failed_rows: int
    errors: list[dict[str, Any]] = Field(default_factory=list)
    skipped_identical: int = 0
    skipped_conflict: int = 0
