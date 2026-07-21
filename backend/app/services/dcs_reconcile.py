"""DCSLIMS 导入：按 run_uid 校对（结构化列 + raw 回退）。"""

from __future__ import annotations

from typing import Any

from app.models import DcslimsSequencingRun
from app.services.dcs_record_sync import DCS_RAW_STATUS_KEY
from app.services.module_services import _to_float

DCS_ROW_FIELD_MAP: dict[str, str] = {
    "生产样品编号": "production_sample_id",
    "数据文件名称": "data_file_name",
    "文库号": "library_code",
    "Barcode号": "barcode",
    "任务单号": "task_order_no",
    "状态": "delivery_status",
    "项目编号": "project_code",
    "项目名称": "project_name",
    "测序平台": "platform",
    "测序类型": "seq_type",
    ">Q30%(total)": "q30_percent",
    "BaseNum": "raw_data_gb",
    "加测样品编号": "retest_sample_id",
    "加测样品编号 ": "retest_sample_id",
    "加测状态": "retest_status",
}

COMPARE_FIELDS: list[tuple[str, str]] = [
    ("production_sample_id", "生产样品编号"),
    ("data_file_name", "数据文件名称"),
    ("library_code", "文库号"),
    ("barcode", "Barcode"),
    ("task_order_no", "任务单号"),
    ("delivery_status", "状态"),
    ("project_code", "项目编号"),
    ("seq_type", "测序类型"),
    ("q30_percent", "Q30"),
    ("raw_data_gb", "数据量"),
    ("retest_sample_id", "加测样品编号"),
    ("retest_status", "加测状态"),
]

_FLOAT_FIELDS = frozenset({"q30_percent", "raw_data_gb"})
_FIELD_CN = {fn: cn for cn, fn in DCS_ROW_FIELD_MAP.items() if cn != "加测样品编号 "}


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def _normalize(field: str, value: Any) -> Any:
    if _is_empty(value):
        return None
    if field in _FLOAT_FIELDS:
        return _to_float(value)
    if field == "barcode" and value is not None:
        return str(value).strip()
    return str(value).strip()


def _field_from_entity(entity: DcslimsSequencingRun, field: str) -> Any:
    col = getattr(entity, field, None)
    if field == "delivery_status" and not _is_empty(col):
        return col
    if not _is_empty(col):
        return col
    raw = entity.raw
    if isinstance(raw, dict):
        cn = _FIELD_CN.get(field)
        if cn and cn in raw:
            return raw[cn]
        if field == "delivery_status" and DCS_RAW_STATUS_KEY in raw:
            return raw[DCS_RAW_STATUS_KEY]
    return None


def row_to_compare_dict(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for cn, fn in DCS_ROW_FIELD_MAP.items():
        if cn in row:
            val = row[cn]
            if fn in out and _is_empty(val):
                continue
            out[fn] = _normalize(fn, val)
    return out


def entity_to_compare_dict(entity: DcslimsSequencingRun) -> dict[str, Any]:
    # COMPARE_FIELDS 为 (field_en, label_cn)；必须用英文字段名作 key，与 row_to_compare_dict 对齐
    return {fn: _normalize(fn, _field_from_entity(entity, fn)) for fn, _ in COMPARE_FIELDS}


def _values_equal(field: str, a: Any, b: Any) -> bool:
    if _is_empty(a) and _is_empty(b):
        return True
    if field in _FLOAT_FIELDS:
        fa, fb = _to_float(a), _to_float(b)
        if fa is None and fb is None:
            return True
        if fa is None or fb is None:
            return False
        return abs(fa - fb) < 1e-6
    return _normalize(field, a) == _normalize(field, b)


def compare_dcs_dicts(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[bool, list[dict]]:
    diffs = []
    for field, label in COMPARE_FIELDS:
        ev, iv = existing.get(field), incoming.get(field)
        if not _values_equal(field, ev, iv):
            diffs.append(
                {
                    "field": field,
                    "label": label,
                    "existing": _normalize(field, ev),
                    "incoming": _normalize(field, iv),
                }
            )
    return len(diffs) == 0, diffs


def apply_dcs_duplicate_info(
    row_item: dict[str, Any],
    existing: DcslimsSequencingRun | None,
) -> None:
    if not existing:
        row_item["_dup_status"] = "new"
        row_item["_dup_action"] = "import"
        row_item.pop("_existing", None)
        row_item.pop("_dup_diffs", None)
        return
    inc = row_to_compare_dict(row_item)
    ex = entity_to_compare_dict(existing)
    identical, diffs = compare_dcs_dicts(ex, inc)
    row_item["_existing"] = {
        "id": existing.id,
        "sample_name": existing.sample_name,
        "run_uid": existing.run_uid,
    }
    if identical:
        row_item["_dup_status"] = "identical"
        row_item["_dup_action"] = "skip"
        row_item["_dup_diffs"] = []
        if row_item.get("_selected", True):
            row_item["_selected"] = False
    else:
        row_item["_dup_status"] = "conflict"
        row_item["_dup_action"] = None
        row_item["_dup_diffs"] = diffs
        row_item["_selected"] = False
