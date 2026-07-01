"""BRMS 华大送样表：按行送样时间、核酸/非核酸判定。"""

from __future__ import annotations

import re
from typing import Any, Callable

from app.services.submitted_at_util import parse_submitted_at

# 样本类型为以下任一（忽略首尾空格；DNA/RNA 不区分大小写）视为核酸
NUCLEIC_TISSUE_TYPES = frozenset({"dna", "rna", "核酸"})


def headers_have_per_row_submitted(headers: list[str]) -> bool:
    return "送样时间" in headers


def classify_brms_sample_kind(tissue_type: Any) -> str:
    """根据「样本类型」列判定 nucleic / raw（非核酸）。"""
    if tissue_type is None:
        return "raw"
    s = str(tissue_type).strip()
    if not s:
        return "raw"
    if s.casefold() in NUCLEIC_TISSUE_TYPES:
        return "nucleic"
    return "raw"


def tissue_type_label(kind: str) -> str:
    return "核酸" if kind == "nucleic" else "非核酸"


def parse_brms_row_submitted_at(value: Any) -> tuple[str | None, str | None]:
    """
    解析单行送样时间。
    返回 (iso_datetime_str, error_message)。
    """
    if value is None or (isinstance(value, str) and not str(value).strip()):
        return None, "送样时间为空"
    parsed = parse_submitted_at(value)
    if not parsed:
        return None, f"送样时间无法识别: {value!s}"
    return parsed.isoformat(), None


def resolve_row_sample_kind(row: dict[str, Any], *, per_row_kind: bool, default_kind: str) -> str:
    if row.get("_sample_kind") in ("nucleic", "raw"):
        return str(row["_sample_kind"])
    if per_row_kind:
        tt = row.get("样本类型")
        if tt is None and row.get("tissue_type"):
            tt = row.get("tissue_type")
        return classify_brms_sample_kind(tt)
    return default_kind


def resolve_row_submitted_at(
    row: dict[str, Any], *, per_row_dates: bool
) -> tuple[str | None, str | None]:
    if not per_row_dates:
        return None, None
    raw_val = row.get("送样时间")
    if raw_val is None and row.get("_submitted_at"):
        return str(row["_submitted_at"]), None
    iso, err = parse_brms_row_submitted_at(raw_val)
    if iso:
        row["_submitted_at"] = iso
    return iso, err


def brms_row_will_import(row: dict[str, Any]) -> bool:
    if row.get("_selected") is False:
        return False
    st = row.get("_dup_status") or "new"
    act = row.get("_dup_action")
    if st == "new":
        return True
    if st == "identical":
        return act == "overwrite"
    if st == "conflict":
        return act == "overwrite"
    return False


def summarize_brms_import_kinds(
    rows: list[dict[str, Any]],
    *,
    per_row_kind: bool,
    default_kind: str,
    will_import: Callable[[dict[str, Any]], bool],
) -> dict[str, int]:
    total = len(rows)
    nucleic = raw = will = will_nucleic = will_raw = 0
    for row in rows:
        kind = resolve_row_sample_kind(row, per_row_kind=per_row_kind, default_kind=default_kind)
        row["_sample_kind"] = kind
        if kind == "nucleic":
            nucleic += 1
        else:
            raw += 1
        if will_import(row):
            will += 1
            if kind == "nucleic":
                will_nucleic += 1
            else:
                will_raw += 1
    return {
        "total_rows": total,
        "nucleic_rows": nucleic,
        "raw_rows": raw,
        "will_import": will,
        "will_import_nucleic": will_nucleic,
        "will_import_raw": will_raw,
    }
