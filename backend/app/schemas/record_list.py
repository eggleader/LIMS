"""列表查询：分页、排序、筛选（全库）。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class RecordListQuery(BaseModel):
    q: str | None = None
    sample_name: str | None = None
    kind: str | None = None  # BRMS only
    project_id: str | None = None
    year: int | None = None
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)
    sort_by: str | None = None
    sort_order: str = Field("desc", pattern="^(asc|desc)$")
    # JSON: {"host_species":["鸭","鸡"],"lifecycle_label":["测序"]}
    filters: dict[str, list[str]] = Field(default_factory=dict)


class RecordExportQuery(BaseModel):
    module: str
    columns: list[dict[str, str]]
    q: str | None = None
    sample_name: str | None = None
    kind: str | None = None
    project_id: str | None = None
    year: int | None = None
    sort_by: str | None = None
    sort_order: str = "desc"
    filters: dict[str, list[str]] = Field(default_factory=dict)
    ids: list[str] | None = None
    max_rows: int = Field(50000, ge=1, le=100000)
