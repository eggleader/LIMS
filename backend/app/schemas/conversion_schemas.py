"""BRMS 入库表格转换相关响应模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TemplateInfo(BaseModel):
    file_name: str
    template_id: str
    sample_type: str
    sample_subtype: str
    container_type: str
    container_spec: str
    species_name: str | None = None
    required_fields: list[str] = Field(default_factory=list)
    headers_cn: list[str] = Field(default_factory=list)


class ContainerOptions(BaseModel):
    container_types: list[str]
    container_specs: list[str]
    sample_types: list[str]


class SampleGroup(BaseModel):
    container_type: str
    container_spec: str
    sample_type: str
    seq_type: str = ""
    row_count: int
    matched_templates: list[TemplateInfo] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    file_name: str
    sheet_name: str
    total_rows: int
    skipped_example_rows: int = 0
    groups: list[SampleGroup] = Field(default_factory=list)
    all_matched_templates: list[TemplateInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    no_template_match: bool = False
    contact_admin: str | None = None
    contact_hint: str | None = None
    transport_preview: dict[str, Any] = Field(default_factory=dict)
    can_auto_split: bool = False
    split_group_count: int = 0
    ambiguous_group_count: int = 0
    unmatched_group_count: int = 0


class ConvertGuide(BaseModel):
    brms_upload_tip: str
    upload_check_reminder: str = ""
    template_id: str
    template_file: str
    transport: dict[str, str] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    need_manual_check: bool = False
    manual_check_hint: str = ""


class ConvertResultMeta(BaseModel):
    template_file: str
    template_id: str
    output_file: str
    converted_rows: int
    skipped_rows: int = 0
    warnings: list[str] = Field(default_factory=list)
    content_base64: str
    guide: ConvertGuide


class ConvertSplitPart(BaseModel):
    template_file: str
    template_id: str
    output_file: str
    converted_rows: int
    group: dict[str, Any] = Field(default_factory=dict)
    content_base64: str
    guide: ConvertGuide
    sample_names: list[str] = Field(default_factory=list)


class ConvertSplitResponse(BaseModel):
    sheet_name: str
    total_rows: int
    part_count: int
    parts: list[ConvertSplitPart] = Field(default_factory=list)
    skipped_groups: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    zip_file: str
    zip_base64: str
    transport: dict[str, str] = Field(default_factory=dict)
    need_manual_check: bool = False
    manual_check_hint: str = ""
    upload_check_reminder: str = ""
