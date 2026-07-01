from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class BrmsRecordUpdate(BaseModel):
    sample_name: str | None = None
    sample_kind: str | None = None
    host_species: str | None = None
    tissue_type: str | None = None
    collection_date: str | None = None
    volume: str | None = None
    region: str | None = None
    habitat: str | None = None
    notes: str | None = None
    concentration: float | None = None
    rin: float | None = None
    status: str | None = None
    project_id: str | None = None
    is_mixed_pool: bool | None = None
    exclude_from_stats: bool | None = None


class ZblimsRecordUpdate(BaseModel):
    customer_sample_name: str | None = None
    sample_code: str | None = None
    derivative_code: str | None = None
    batch_no: str | None = None
    concentration: float | None = None
    volume: float | None = None
    total_ug: float | None = None
    rin: float | None = None
    ratio_28s_18s: float | None = None
    elution_buffer: str | None = None
    result_note: str | None = None
    link_status: str | None = None
    project_id: str | None = None


class BatchIdsRequest(BaseModel):
    ids: list[str] = Field(..., min_length=1)


class BatchUpdateRequest(BaseModel):
    ids: list[str] = Field(..., min_length=1)
    patch: dict[str, Any] = Field(default_factory=dict)


class DcslimsRecordUpdate(BaseModel):
    sample_name: str | None = None
    production_sample_id: str | None = None
    data_file_name: str | None = None
    library_code: str | None = None
    barcode: str | None = None
    task_order_no: str | None = None
    delivery_status: str | None = None
    retest_sample_id: str | None = None
    retest_status: str | None = None
    is_retest: bool | None = None
    platform: str | None = None
    seq_type: str | None = None
    q30_percent: float | None = None
    raw_data_gb: float | None = None
    link_status: str | None = None
    project_id: str | None = None
