"""DCSLIMS：delivery_status 与 Excel raw「状态」列同步。"""

from __future__ import annotations

from typing import Any

from app.models import DcslimsSequencingRun

DCS_RAW_STATUS_KEY = "状态"
DCS_DELIVERY_TERMINATED = "终止"


def merge_dcs_excel_fields(
    raw: dict[str, Any] | None, delivery_status: str | None
) -> dict[str, Any]:
    """列表展示用：以模型字段 delivery_status 覆盖 raw 中的「状态」。"""
    if not raw or not isinstance(raw, dict):
        excel: dict[str, Any] = {}
    else:
        skip = {"_row_id", "_selected", "_errors"}
        excel = {
            str(k): v
            for k, v in raw.items()
            if k not in skip and not str(k).startswith("_")
        }
    if delivery_status is not None and str(delivery_status).strip():
        excel[DCS_RAW_STATUS_KEY] = delivery_status
    return excel


def sync_dcs_raw_delivery_status(run: DcslimsSequencingRun) -> None:
    """保存编辑后写回 raw，避免列表仍显示 Excel 旧状态。"""
    raw = dict(run.raw) if isinstance(run.raw, dict) else {}
    if run.delivery_status is not None:
        raw[DCS_RAW_STATUS_KEY] = run.delivery_status
    run.raw = raw
