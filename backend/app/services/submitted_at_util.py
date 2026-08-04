"""送样时间解析与统计用时间列。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import InstrumentedAttribute

_CN_DATE_RE = re.compile(
    r"^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?\s*$"
)


def _parse_ymd_parts(y: int, m: int, d: int) -> datetime | None:
    if not (1900 <= y <= 2100 and 1 <= m <= 12 and 1 <= d <= 31):
        return None
    try:
        return datetime(y, m, d)
    except ValueError:
        return None


def _parse_flexible_date_string(s: str) -> datetime | None:
    s = s.strip()
    if not s:
        return None
    m = _CN_DATE_RE.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if m.group(4) is not None:
            hh, mm = int(m.group(4)), int(m.group(5))
            ss = int(m.group(6) or 0)
            try:
                return datetime(y, mo, d, hh, mm, ss)
            except ValueError:
                return None
        return _parse_ymd_parts(y, mo, d)
    # 2026/1/1、2026-01-01、2026.1.1（可带时分秒）
    head = s.split()[0] if " " in s else s
    for sep in ("/", "-", "."):
        if sep not in head:
            continue
        parts = [p for p in head.split(sep) if p != ""]
        if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
            dt = _parse_ymd_parts(int(parts[0]), int(parts[1]), int(parts[2]))
            if dt:
                return dt
    return None


def excel_serial_to_date_str(value: float) -> str | None:
    """Excel 日期序列号（如 46046）→ YYYY-MM-DD。"""
    try:
        base = datetime(1899, 12, 30)
        d = base + timedelta(days=float(value))
        return d.strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_collection_date(value: Any) -> str | None:
    """采集/送样日期统一为 YYYY-MM-DD（含 Excel 序列号与多种文本格式）。"""
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, (int, float)) and float(value) > 10000:
        serial = excel_serial_to_date_str(float(value))
        if serial:
            return serial
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() and int(s) > 10000:
            serial = excel_serial_to_date_str(float(s))
            if serial:
                return serial
    parsed = parse_submitted_at(value)
    if parsed:
        return parsed.strftime("%Y-%m-%d")
    s = str(value).strip()
    return s or None


def parse_submitted_at(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and float(value) > 10000:
        serial = excel_serial_to_date_str(float(value))
        if serial:
            return datetime.strptime(serial, "%Y-%m-%d")
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() and int(s) > 10000:
            serial = excel_serial_to_date_str(float(s))
            if serial:
                return datetime.strptime(serial, "%Y-%m-%d")
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    s = str(value).strip()
    if not s:
        return None
    flex = _parse_flexible_date_string(s)
    if flex:
        return flex
    # 前端 date-picker 常传 2026-05-27T00:00:00
    iso = s.replace("Z", "").replace("z", "")[:19]
    if "T" in iso:
        try:
            return datetime.fromisoformat(iso)
        except ValueError:
            pass
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            return datetime.strptime(iso.replace("T", " "), fmt.replace("T", " "))
        except ValueError:
            continue
    return None


def extract_submitted_at_from_shipping_meta(meta: dict[str, Any] | None) -> datetime | None:
    """从华大送样表第 1–3 行元信息解析送样日期/时间。"""
    if not meta:
        return None
    shipping = meta.get("shipping_meta") or meta
    header_rows = shipping.get("header_rows") if isinstance(shipping, dict) else None
    if not header_rows:
        return None
    for row_key in ("row3", "row2", "row1"):
        cells = header_rows.get(row_key) or []
        if not cells:
            continue
        labels = " ".join(str(c.get("value") or "") for c in cells)
        if "送样日" not in labels and "送样时间" not in labels:
            continue
        for c in cells:
            v = c.get("value")
            if isinstance(v, (datetime, date)):
                return parse_submitted_at(v)
        for c in cells:
            parsed = parse_submitted_at(c.get("value"))
            if parsed:
                return parsed
    return None


def stats_time_column(model_attr_submitted: InstrumentedAttribute, model_attr_entered: InstrumentedAttribute):
    """统计筛选：优先送样/交付时间（submitted_at），历史数据回退录入时间。"""
    return func.coalesce(model_attr_submitted, model_attr_entered)


def extract_dcs_delivery_at(row: dict[str, Any] | None) -> datetime | None:
    """从 DCS 行（Excel/raw）解析「交付时间」；仅年份等无法识别的值视为缺失。"""
    if not isinstance(row, dict):
        return None
    raw = row.get("交付时间")
    if raw is None:
        return None
    if isinstance(raw, str) and not raw.strip():
        return None
    parsed = parse_submitted_at(raw)
    if not parsed:
        return None
    # 仅年份（如 2025）会被 parse 失败；若误解析为当年 1 月 1 日且原文过短则仍视为无效
    if isinstance(raw, (int, float)) and float(raw) < 10000:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if s.isdigit() and len(s) <= 4:
            return None
    return parsed


def resolve_dcs_submitted_at(
    row: dict[str, Any] | None,
    entered_at: datetime | None,
) -> tuple[datetime, bool]:
    """
    DCS 统计时间：优先表格「交付时间」，缺失则回退上传/录入时间。
    返回 (submitted_at, used_delivery_time)。
    """
    delivery = extract_dcs_delivery_at(row)
    if delivery is not None:
        return delivery, True
    fallback = entered_at or datetime.utcnow()
    return fallback, False


def sql_year_label(column, dialect_name: str):
    """按数据库方言提取年份标签（SQLite strftime / PostgreSQL to_char）。"""
    if dialect_name == "postgresql":
        return func.to_char(column, "YYYY")
    return func.strftime("%Y", column)
