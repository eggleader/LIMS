"""ZBLIMS 导入：库内记录校对（结构化列 + raw 回退）。"""

from __future__ import annotations

from typing import Any

from app.models import ZblimsExtraction
from app.services.module_services import _to_float

ZBLIMS_ROW_FIELD_MAP: dict[str, str] = {
    "样本编号": "sample_code",
    "浓度(ng/μL)": "concentration",
    "体积(μL)": "volume",
    "总量(μg)": "total_ug",
    "RIN/RQN": "rin",
    "28S/18S": "ratio_28s_18s",
    "核酸洗脱液": "elution_buffer",
    "结果说明": "result_note",
}

COMPARE_FIELDS: list[tuple[str, str]] = [
    ("sample_code", "样本编号"),
    ("concentration", "浓度"),
    ("volume", "体积"),
    ("total_ug", "总量"),
    ("rin", "RIN"),
    ("ratio_28s_18s", "28S/18S"),
    ("elution_buffer", "核酸洗脱液"),
    ("result_note", "结果说明"),
]

_FLOAT_FIELDS = frozenset({"concentration", "volume", "total_ug", "rin", "ratio_28s_18s"})
_FIELD_CN = {fn: cn for cn, fn in ZBLIMS_ROW_FIELD_MAP.items()}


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
    return str(value).strip()


def _field_from_entity(entity: ZblimsExtraction, field: str) -> Any:
    col = getattr(entity, field, None)
    if not _is_empty(col):
        return col
    raw = entity.raw
    if isinstance(raw, dict):
        cn = _FIELD_CN.get(field)
        if cn and cn in raw:
            return raw[cn]
    return None


def row_to_compare_dict(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for cn, fn in ZBLIMS_ROW_FIELD_MAP.items():
        out[fn] = _normalize(fn, row.get(cn))
    return out


def entity_to_compare_dict(entity: ZblimsExtraction) -> dict[str, Any]:
    return {fn: _normalize(fn, _field_from_entity(entity, fn)) for _, fn in ZBLIMS_ROW_FIELD_MAP.items()}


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


def compare_zblims_dicts(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[bool, list[dict]]:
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


def apply_zblims_duplicate_info(
    row_item: dict[str, Any],
    existing: ZblimsExtraction | None,
) -> None:
    if not existing:
        row_item["_dup_status"] = "new"
        row_item["_dup_action"] = "import"
        row_item.pop("_existing", None)
        row_item.pop("_dup_diffs", None)
        return
    inc = row_to_compare_dict(row_item)
    ex = entity_to_compare_dict(existing)
    identical, diffs = compare_zblims_dicts(ex, inc)
    row_item["_existing"] = {
        "id": existing.id,
        "customer_sample_name": existing.customer_sample_name,
        "derivative_code": existing.derivative_code,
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
