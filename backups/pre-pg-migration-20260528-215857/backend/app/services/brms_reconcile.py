"""BRMS 导入：样本名称与库内记录校对。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BrmsSample
from app.services.brms_import_util import classify_brms_sample_kind
from app.services.module_services import BrmsService, _map_row, _to_float
from app.services.submitted_at_util import normalize_collection_date, parse_submitted_at

# Excel 列名 -> 系统字段（与 import_flow.commit_brms 一致，并含核酸扩展列）
BRMS_ROW_FIELD_MAP: dict[str, str] = {
    "物种来源": "host_species",
    "样本类型": "tissue_type",
    "采集时间": "collection_date",
    "体积": "volume",
    "样本容器类型": "container_type",
    "样本容器规格": "container_spec",
    "载液": "preservative",
    "测序类型": "seq_type_planned",
    "样本存储条件": "storage_condition",
    "采样地区": "region",
    "生境": "habitat",
    "备注": "notes",
    "浓度(ng/ul)": "concentration",
    "浓度(ng/μL)": "concentration",
    "A280/A260": "a280_a260",
    "A260/A230": "a260_a230",
    "完整性(RIN)": "rin",
}

# 系统字段 -> Excel 列名（用于从 raw 回退读取历史导入数据）
_FIELD_CN: dict[str, str] = {fn: cn for cn, fn in BRMS_ROW_FIELD_MAP.items()}

COMPARE_FIELDS: list[tuple[str, str]] = [
    ("sample_kind", "核酸/非核酸"),
    ("host_species", "物种来源"),
    ("tissue_type", "样本类型"),
    ("collection_date", "采集时间"),
    ("volume", "体积"),
    ("container_type", "容器类型"),
    ("container_spec", "容器规格"),
    ("preservative", "载液"),
    ("seq_type_planned", "测序类型"),
    ("storage_condition", "存储条件"),
    ("concentration", "浓度"),
    ("a280_a260", "A280/A260"),
    ("a260_a230", "A260/A230"),
    ("rin", "RIN"),
    ("region", "采样地区"),
    ("habitat", "生境"),
    ("notes", "备注"),
]

_FLOAT_FIELDS = frozenset({"concentration", "a280_a260", "a260_a230", "rin"})
_EMPTY_MARKERS = frozenset({"—", "-", "NA", "N/A", "无", "unknown", "UNKNOWN", "Unknown", "不详", "/"})
_DATE_FIELDS = frozenset({"collection_date"})


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        s = value.strip()
        return not s or s in _EMPTY_MARKERS
    return False


def _normalize_date(value: Any) -> str | None:
    if _is_empty(value):
        return None
    return normalize_collection_date(value)


def _sample_field_value(sample: BrmsSample, field: str) -> Any:
    """优先读结构化列；历史数据仅在 raw 中时从 Excel 原始列名回退。"""
    col_val = getattr(sample, field, None)
    if not _is_empty(col_val):
        return col_val
    raw = sample.raw
    if not isinstance(raw, dict):
        return None
    cn = _FIELD_CN.get(field)
    if cn and cn in raw:
        return raw[cn]
    return None


def brms_row_to_mapped(row: dict[str, Any], sample_name: str | None = None) -> dict[str, Any]:
    """将 Excel 行转为 upsert 用的 mapped 字段（含容器/测序等扩展列）。"""
    mapped: dict[str, Any] = {}
    if sample_name:
        mapped["sample_name"] = str(sample_name).strip()
    for cn, fn in BRMS_ROW_FIELD_MAP.items():
        if cn in row and row[cn] is not None and str(row[cn]).strip() != "":
            mapped[fn] = row[cn]
    if mapped.get("collection_date"):
        mapped["collection_date"] = _normalize_date(mapped["collection_date"])
    return mapped


def _normalize(field: str, value: Any) -> Any:
    if field in _DATE_FIELDS:
        return _normalize_date(value)
    if value is None:
        return None
    if field in _FLOAT_FIELDS:
        return _to_float(value)
    if isinstance(value, (int, float)) and field not in _FLOAT_FIELDS:
        # 体积等：Excel 数字与库内字符串 "10" 统一
        if isinstance(value, float) and value == int(value):
            return str(int(value))
        return str(value).strip()
    if isinstance(value, str):
        s = value.strip()
        if not s or s in _EMPTY_MARKERS:
            return None
        if field in _FLOAT_FIELDS:
            return _to_float(s)
        return s
    if isinstance(value, float):
        return round(value, 6) if field in _FLOAT_FIELDS else value
    return value


def _effective_sample_kind(stored_kind: str | None, tissue_type: Any) -> str:
    """比对用：有样本类型时以 DNA/RNA/核酸 规则为准，与导入逻辑一致。"""
    tt = _normalize("tissue_type", tissue_type)
    if tt:
        return classify_brms_sample_kind(tt)
    if stored_kind in ("nucleic", "raw"):
        return stored_kind
    return "raw"


def _values_equal(field: str, existing: Any, incoming: Any) -> bool:
    if field == "sample_kind":
        return existing == incoming
    if _is_empty(existing) and _is_empty(incoming):
        return True
    if field in _FLOAT_FIELDS:
        ef, inf = _to_float(existing), _to_float(incoming)
        if ef is None and inf is None:
            return True
        if ef is None or inf is None:
            return False
        return abs(ef - inf) < 1e-6
    ev = _normalize(field, existing)
    iv = _normalize(field, incoming)
    if ev == iv:
        return True
    # 纯数字字符串与数值等价（如体积 "50" vs 50）
    if field not in _FLOAT_FIELDS and not _is_empty(ev) and not _is_empty(iv):
        try:
            if float(ev) == float(iv):
                return True
        except (TypeError, ValueError):
            pass
    return False


def row_to_compare_dict(row: dict[str, Any], mapping: dict[str, str], kind: str) -> dict[str, Any]:
    mapped = _map_row(row, mapping) if mapping else {}
    out: dict[str, Any] = {}
    for cn, fn in BRMS_ROW_FIELD_MAP.items():
        val = None
        if cn in row:
            val = row[cn]
        elif fn in mapped:
            val = mapped[fn]
        out[fn] = _normalize(fn, val)
    tissue = out.get("tissue_type")
    out["sample_kind"] = _effective_sample_kind(kind, tissue)
    return out


def entity_to_compare_dict(sample: BrmsSample) -> dict[str, Any]:
    tissue = _normalize("tissue_type", _sample_field_value(sample, "tissue_type"))
    out: dict[str, Any] = {
        "sample_kind": _effective_sample_kind(sample.sample_kind, tissue),
        "tissue_type": tissue,
    }
    for field, _label in COMPARE_FIELDS:
        if field in ("sample_kind", "tissue_type"):
            continue
        out[field] = _normalize(field, _sample_field_value(sample, field))
    return out


def _display_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float):
        s = f"{value:g}"
        return s
    return str(value)


def compare_brms_dicts(existing: dict[str, Any], incoming: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    diffs: list[dict[str, Any]] = []
    for field, label in COMPARE_FIELDS:
        ev = existing.get(field)
        iv = incoming.get(field)
        if not _values_equal(field, ev, iv):
            diffs.append(
                {
                    "field": field,
                    "label": label,
                    "existing": _display_value(_normalize(field, ev)),
                    "incoming": _display_value(_normalize(field, iv)),
                }
            )
    return len(diffs) == 0, diffs


def existing_record_snapshot(sample: BrmsSample) -> dict[str, Any]:
    d = entity_to_compare_dict(sample)
    d["id"] = sample.id
    d["sample_name"] = sample.sample_name
    d["sample_kind_label"] = "核酸" if sample.sample_kind == "nucleic" else "非核酸"
    return d


def apply_brms_duplicate_info(
    row_item: dict[str, Any],
    mapping: dict[str, str],
    kind: str,
    existing: BrmsSample | None,
) -> None:
    """写入 _dup_status / _dup_action / _existing / _dup_diffs（无 DB 查询）。"""
    raw = {k: v for k, v in row_item.items() if not k.startswith("_")}
    name = raw.get("客户样本名称") or raw.get("sample_name")
    if not name or not str(name).strip():
        row_item["_dup_status"] = "new"
        row_item["_dup_action"] = "import"
        row_item.pop("_existing", None)
        row_item.pop("_dup_diffs", None)
        return

    if not existing:
        row_item["_dup_status"] = "new"
        row_item["_dup_action"] = "import"
        row_item.pop("_existing", None)
        row_item.pop("_dup_diffs", None)
        return

    inc = row_to_compare_dict(raw, mapping, kind)
    ex = entity_to_compare_dict(existing)
    identical, diffs = compare_brms_dicts(ex, inc)
    row_item["_existing"] = existing_record_snapshot(existing)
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


async def attach_brms_duplicate_info(
    db: AsyncSession,
    row_item: dict[str, Any],
    mapping: dict[str, str],
    kind: str,
    svc: BrmsService | None = None,
    existing_by_name: dict[str, BrmsSample] | None = None,
) -> None:
    """写入 _dup_status；可传入 existing_by_name 避免逐行查询。"""
    raw = {k: v for k, v in row_item.items() if not k.startswith("_")}
    name = raw.get("客户样本名称") or raw.get("sample_name")
    existing: BrmsSample | None = None
    if name and str(name).strip():
        nm = str(name).strip()
        if existing_by_name is not None:
            existing = existing_by_name.get(nm)
        else:
            svc = svc or BrmsService()
            existing = await svc.find_by_name(db, nm)
    apply_brms_duplicate_info(row_item, mapping, kind, existing)


def summarize_duplicates(rows: list[dict[str, Any]]) -> dict[str, int]:
    new_n = identical_n = conflict_n = 0
    for r in rows:
        st = r.get("_dup_status", "new")
        if st == "identical":
            identical_n += 1
        elif st == "conflict":
            conflict_n += 1
        else:
            new_n += 1
    return {
        "new": new_n,
        "identical": identical_n,
        "conflict": conflict_n,
        "total": len(rows),
    }
