"""华大送样表 → BRMS 入库模板转换。"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.styles import Font

from app.config import settings
from app.importers.brms_bgi import detect_brms_kind
from app.importers.excel_utils import load_sheet_rows

# 容器类型别名：送样表常用「离心管」，部分入库模板写「EP管」
CONTAINER_TYPE_ALIASES: dict[str, set[str]] = {
    "离心管": {"离心管", "EP管", "ep管"},
    "EP管": {"离心管", "EP管", "ep管"},
    "冻存管": {"冻存管"},
}

NUCLEIC_SAMPLE_TYPES = {"DNA", "RNA", "核酸"}

# 送样表列名 → 逻辑字段（兼容旧版「体积」与新版「体积（ul）」）
SOURCE_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "客户样本名称": ("客户样本名称",),
    "采集时间": ("采集时间",),
    "体积": ("体积（ul）", "体积(ul)", "体积（μl）", "体积(μl)", "体积（µl）", "体积",),
    "样本容器类型": ("样本容器类型",),
    "样本容器规格": ("样本容器规格",),
    "载液": ("载液",),
    "测序类型": ("测序类型",),
    "样本存储条件": ("样本存储条件",),
    "样本类型": ("样本类型",),
    "浓度": ("浓度(ng/ul)", "浓度(ng/μl)", "浓度(ng/μL)", "浓度"),
    "OD260/280": ("OD260/280", "A280/A260", "A260/A280"),
    "OD260/230": ("OD260/230", "A260/A230"),
    "物种来源": ("物种来源",),
    "采样地区": ("采样地区",),
    "生境": ("生境",),
    "备注": ("备注",),
}

CONTACT_ADMIN_NAME = "郭金旦"
NO_TEMPLATE_HINT = f"没有满足要求的入库模板，请勿强行转换，请联系管理员「{CONTACT_ADMIN_NAME}」。"
UPLOAD_CHECK_REMINDER = (
    "上传此表到 BRMS 前请务必人工检查一遍；"
    f"发现任何系统 bug 请联系管理员「{CONTACT_ADMIN_NAME}」。"
)

# 入库表「溶剂」备选；载液无法匹配时默认「纯水」
SOLVENT_OPTIONS = ("纯水", "TE", "EB", "无水乙醇", "丙乙醇", "干粉", "AE", "TB", "AVE")
DEFAULT_SOLVENT = "纯水"

# 表头区标签（用于定位相邻单元格取值）
_SHIPPING_LABELS = {
    "送样单位",
    "寄件人姓名",
    "送样方联系人姓名",
    "寄送方式",
    "快递公司",
    "快递单号",
    "单号",
    "寄件人地址",
    "寄件人电话",
    "送样方联系电话",
    "备注",
    "送样日期",
    "送样时间",
}

_CHINA_PROVINCES = (
    "北京", "天津", "上海", "重庆",
    "河北", "山西", "辽宁", "吉林", "黑龙江",
    "江苏", "浙江", "安徽", "福建", "江西", "山东",
    "河南", "湖北", "湖南", "广东", "海南",
    "四川", "贵州", "云南", "陕西", "甘肃", "青海", "台湾",
    "内蒙古", "广西", "西藏", "宁夏", "新疆",
    "香港", "澳门",
)

# 入库表中文表头 → 逻辑映射键
INBOUND_HEADER_MAP: dict[str, str] = {
    "序号": "line_num",
    "客户样本名称": "sample_name",
    "溶剂": "solvent",
    "是否经过RNase处理": "rnase",
    "检测方法": "test_method",
    "总量(μg)": "total_ug",
    "体积(μl)": "volume_ul",
    "体积": "volume_ul",
    "浓度(ng/μl)": "concentration",
    "浓度(ng/ul)": "concentration",
    "片段大小": "fragment_size",
    "OD260/280": "od260_280",
    "OD260/230": "od260_230",
    "28S/18S": "ratio_28s_18s",
    "孔板": "hole_plate",
    "孔位": "hole_position",
    "barcode": "barcode",
    "备注": "remark",
    "科": "family",
    "属": "genus",
    "种": "species",
    "洲/洋": "continent",
    "国家": "country",
    "省": "province",
    "市/县": "city",
    "采集人": "collector",
    "保藏方法": "storage",
    "采集时间": "collection_time",
    "扩展10": "ext10",
}


@dataclass(frozen=True)
class TemplateMeta:
    file_name: str
    path: Path
    template_id: str
    sample_type: str
    sample_subtype: str
    container_type: str
    container_spec: str
    species_name: str | None
    required_fields: tuple[str, ...]
    headers_cn: tuple[str, ...]


def templates_dir() -> Path:
    return Path(settings.lims_data_dir) / "example" / "BRMS入库模板"


def _normalize_text(v: Any) -> str:
    if v is None:
        return ""
    return str(v).strip()


def _is_red_font(font: Font | None) -> bool:
    if not font or not font.color:
        return False
    rgb = font.color.rgb
    if rgb is None:
        return False
    s = str(rgb).upper()
    # theme colors may not be rgb; openpyxl returns 'FFC00000' / 'FFFF0000' etc.
    return s.endswith("FF0000") or s.endswith("C00000") or "FF0000" in s


def _split_container_token(token: str) -> tuple[str, str] | None:
    """处理「冻存管5ml」这类缺连字符的命名。"""
    m = re.match(r"^(冻存管|离心管|EP管|ep管)[\s_-]*(\d+(?:\.\d+)?\s*[mμu]?[lL])$", token)
    if m:
        return m.group(1), m.group(2).replace(" ", "").lower().replace("μ", "u").replace("µ", "u")
    return None


def parse_template_filename(stem: str) -> dict[str, str | None]:
    """
    模板编号-样本类型-样本子类型-样本容器类型-样本容器规格[-物种名称]
    """
    parts = stem.split("-")
    if len(parts) < 4:
        raise ValueError(f"无法解析模板文件名: {stem}")

    template_id = parts[0]
    sample_type = parts[1]
    # 末尾可能是物种；容器规格通常含 ml / μl
    species_name: str | None = None
    container_type: str | None = None
    container_spec: str | None = None
    sample_subtype: str

    # 先尝试标准 5/6 段
    if len(parts) >= 5:
        # 从后往前找规格
        # parts: id, type, subtype..., container, spec[, species]
        # subtype 可能含连字符（如 Total RNA（人、小鼠）无连字符）
        # 文件名里 subtype 一般不带额外 '-'，但保险起见：
        # 取 parts[2] 为 subtype，parts[3] container，parts[4] spec，parts[5:] species
        if len(parts) == 4:
            # 已在上面排除
            pass
        sample_subtype = parts[2]
        rest = parts[3:]
        if len(rest) == 1:
            split = _split_container_token(rest[0])
            if not split:
                raise ValueError(f"无法解析容器信息: {stem}")
            container_type, container_spec = split
        elif len(rest) == 2:
            container_type, container_spec = rest[0], rest[1]
        else:
            # 冻存管-2ml-蚊子 或 可能的多段
            container_type, container_spec = rest[0], rest[1]
            species_name = "-".join(rest[2:]) if len(rest) > 2 else None
    else:
        # 4 段：如 18-组织-全虫-冻存管5ml
        sample_subtype = parts[2]
        split = _split_container_token(parts[3])
        if not split:
            raise ValueError(f"无法解析模板文件名: {stem}")
        container_type, container_spec = split

    assert container_type is not None and container_spec is not None
    return {
        "template_id": template_id,
        "sample_type": sample_type,
        "sample_subtype": sample_subtype,
        "container_type": container_type,
        "container_spec": _normalize_spec(container_spec),
        "species_name": species_name,
    }


def _normalize_spec(spec: str) -> str:
    s = _normalize_text(spec).lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    return s


def _normalize_container_type(ct: str) -> str:
    return _normalize_text(ct)


def container_types_compatible(a: str, b: str) -> bool:
    na, nb = _normalize_container_type(a), _normalize_container_type(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    aliases_a = CONTAINER_TYPE_ALIASES.get(na, {na})
    aliases_b = CONTAINER_TYPE_ALIASES.get(nb, {nb})
    return bool(aliases_a & aliases_b)


def _read_template_headers(path: Path) -> tuple[list[str], list[str]]:
    """返回 (中文表头, 红色必填中文表头)。"""
    wb = load_workbook(path, data_only=False)
    try:
        ws = wb[wb.sheetnames[0]]
        headers: list[str] = []
        required: list[str] = []
        for col in range(1, ws.max_column + 1):
            cell = ws.cell(2, col)
            val = cell.value
            if val is None:
                continue
            name = str(val).strip()
            if not name:
                continue
            headers.append(name)
            if _is_red_font(cell.font):
                required.append(name)
        return headers, required
    finally:
        wb.close()


_TEMPLATE_CACHE: list[TemplateMeta] | None = None


def load_templates(force_reload: bool = False) -> list[TemplateMeta]:
    global _TEMPLATE_CACHE
    if _TEMPLATE_CACHE is not None and not force_reload:
        return _TEMPLATE_CACHE
    root = templates_dir()
    if not root.is_dir():
        _TEMPLATE_CACHE = []
        return _TEMPLATE_CACHE
    items: list[TemplateMeta] = []
    for path in sorted(root.glob("*.xlsx")):
        if path.name.startswith("~$"):
            continue
        try:
            meta = parse_template_filename(path.stem)
            headers, required = _read_template_headers(path)
        except Exception:
            continue
        items.append(
            TemplateMeta(
                file_name=path.name,
                path=path,
                template_id=str(meta["template_id"]),
                sample_type=str(meta["sample_type"]),
                sample_subtype=str(meta["sample_subtype"]),
                container_type=str(meta["container_type"]),
                container_spec=str(meta["container_spec"]),
                species_name=meta["species_name"],
                required_fields=tuple(required),
                headers_cn=tuple(headers),
            )
        )
    _TEMPLATE_CACHE = items
    return items


def template_to_dict(t: TemplateMeta) -> dict[str, Any]:
    # 入库模板常带大量扩展列，接口只返回前 40 个有意义表头即可
    headers = [h for h in t.headers_cn if not (h.startswith("扩展") and h[2:].isdigit() and int(h[2:]) > 10)]
    if len(headers) > 40:
        headers = headers[:40]
    return {
        "file_name": t.file_name,
        "template_id": t.template_id,
        "sample_type": t.sample_type,
        "sample_subtype": t.sample_subtype,
        "container_type": t.container_type,
        "container_spec": t.container_spec,
        "species_name": t.species_name,
        "required_fields": list(t.required_fields),
        "headers_cn": headers,
    }


def list_container_options() -> dict[str, list[str]]:
    templates = load_templates()
    types: set[str] = set()
    specs: set[str] = set()
    sample_types: set[str] = set()
    for t in templates:
        types.add(t.container_type)
        # 同时暴露别名，便于与送样表对齐
        if t.container_type in ("EP管", "离心管"):
            types.add("离心管")
            types.add("EP管")
        specs.add(t.container_spec)
        sample_types.add(t.sample_type)
    return {
        "container_types": sorted(types),
        "container_specs": sorted(specs, key=lambda x: (len(x), x)),
        "sample_types": sorted(sample_types),
    }


def filter_templates(
    container_type: str | None = None,
    container_spec: str | None = None,
    sample_type: str | None = None,
    species_name: str | None = None,
) -> list[TemplateMeta]:
    """按优先级筛选：容器类型+规格优先，再样本类型，再物种。"""
    result = list(load_templates())

    if container_type:
        result = [t for t in result if container_types_compatible(t.container_type, container_type)]
    if container_spec:
        ns = _normalize_spec(container_spec)
        result = [t for t in result if _normalize_spec(t.container_spec) == ns]

    if sample_type:
        st_raw = _normalize_text(sample_type)
        st = st_raw.upper()
        if st in ("DNA", "RNA"):
            result = [t for t in result if t.sample_type.upper() == st]
        elif st == "核酸":
            result = [t for t in result if t.sample_type.upper() in ("DNA", "RNA")]
        else:
            tissue = [t for t in result if t.sample_type.upper() not in ("DNA", "RNA")]
            # 有容器条件时：先收窄到组织类，再尽量按子类型匹配；无命中则保留组织类供确认
            if tissue:
                by_subtype = [
                    t
                    for t in tissue
                    if t.sample_subtype == st_raw
                    or st_raw in t.sample_subtype
                    or t.sample_type == st_raw
                ]
                result = by_subtype or tissue
            else:
                result = tissue

    if species_name:
        sn = _normalize_text(species_name)
        preferred = [t for t in result if t.species_name and sn in t.species_name]
        if preferred:
            result = preferred
    return result


def _prefer_by_seq_type(matched: list[TemplateMeta], seq_type: str | None) -> list[TemplateMeta]:
    """按送样表「测序类型」收窄子类型，例如 宏基因组 → 宏基因组DNA。"""
    hint = _normalize_text(seq_type)
    if not hint or len(matched) <= 1:
        return matched
    # 关键词：送样测序类型 ↔ 模板子类型
    rules = (
        ("宏基因组", ("宏基因组",)),
        ("转录组", ("RNA", "Total RNA", "转录")),
        ("扩增", ("PCR", "扩增")),
        ("PCR", ("PCR", "扩增")),
    )
    for key, needles in rules:
        if key not in hint:
            continue
        preferred = [
            t
            for t in matched
            if any(n.lower() in (t.sample_subtype or "").lower() or n.lower() in (t.sample_type or "").lower() for n in needles)
        ]
        if preferred:
            return preferred
    # 通用：测序类型文本出现在子类型中
    soft = [t for t in matched if hint in (t.sample_subtype or "")]
    return soft or matched


def match_templates_for_row(
    container_type: str,
    container_spec: str,
    sample_type: str,
    host_species: str | None = None,
    seq_type: str | None = None,
) -> list[TemplateMeta]:
    """单行匹配：容器优先，再样本类型，再测序类型/物种。"""
    # 第一优先级：容器类型 + 规格
    matched = filter_templates(
        container_type=container_type or None,
        container_spec=container_spec or None,
    )
    if not matched:
        return []

    st = _normalize_text(sample_type)
    st_upper = st.upper()

    # 第二优先级：DNA / RNA
    if st_upper in ("DNA", "RNA"):
        typed = [t for t in matched if t.sample_type.upper() == st_upper]
        if typed:
            matched = typed
    elif st_upper == "核酸":
        typed = [t for t in matched if t.sample_type.upper() in ("DNA", "RNA")]
        if typed:
            matched = typed
    else:
        # 非核酸：优先组织模板；再按子类型/物种收窄
        tissue = [t for t in matched if t.sample_type.upper() not in ("DNA", "RNA")]
        if tissue:
            matched = tissue
        if st:
            by_subtype = [t for t in matched if t.sample_subtype == st or st in t.sample_subtype]
            if by_subtype:
                matched = by_subtype

    # 第三：测序类型（如「宏基因组」优先宏基因组DNA模板）
    matched = _prefer_by_seq_type(matched, seq_type)

    if host_species:
        sn = _normalize_text(host_species)
        by_species = [t for t in matched if t.species_name and (sn in t.species_name or t.species_name in sn)]
        if by_species:
            matched = by_species

    return matched


def _source_get(row: dict[str, Any], logical: str) -> Any:
    for alias in SOURCE_FIELD_ALIASES.get(logical, (logical,)):
        if alias in row and row[alias] is not None and row[alias] != "":
            return row[alias]
    return None


def _is_example_row(row: dict[str, Any]) -> bool:
    name = _normalize_text(_source_get(row, "客户样本名称"))
    note = _normalize_text(_source_get(row, "备注"))
    if not name:
        return False
    if name.startswith("示例") or "示例-" in name or "示例行" in note:
        return True
    return False


def parse_volume_ul(value: Any) -> float | None:
    """将体积转为 μl 纯数字。100ul→100，1ml→1000。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = _normalize_text(value).lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    if not s:
        return None
    m = re.match(r"^([+-]?\d+(?:\.\d+)?)(ul|ml|l)?$", s)
    if not m:
        # 尝试提取数字
        m2 = re.search(r"([+-]?\d+(?:\.\d+)?)", s)
        if not m2:
            return None
        num = float(m2.group(1))
        if "ml" in s and "ul" not in s:
            return num * 1000.0
        return num
    num = float(m.group(1))
    unit = m.group(2) or "ul"
    if unit == "ul":
        return num
    if unit == "ml":
        return num * 1000.0
    if unit == "l":
        return num * 1_000_000.0
    return num


def parse_concentration(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = _normalize_text(value).lower().replace("μ", "u").replace("µ", "u")
    m = re.search(r"([+-]?\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None


def format_collection_time(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    s = _normalize_text(value)
    # Excel 序列日期已在 excel_utils 中尽量规范化
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    return s


def well_coords(index: int) -> tuple[str, str]:
    """0-based index → (孔板 X-n, 孔位 A1..H12)。"""
    plate_no = index // 96 + 1
    pos = index % 96
    row = "ABCDEFGH"[pos // 12]
    col = pos % 12 + 1
    return f"X-{plate_no}", f"{row}{col}"


def extract_province_from_address(address: str | None) -> str:
    """从寄件人地址提取省份/直辖市名；失败返回空串。"""
    text = _normalize_text(address)
    if not text:
        return ""
    # 按长度降序，优先匹配「黑龙江」「内蒙古」等
    for name in sorted(_CHINA_PROVINCES, key=len, reverse=True):
        if text.startswith(name) or name in text[:12]:
            return name
    return ""


def _is_shipping_label(value: Any) -> bool:
    s = _normalize_text(value)
    if not s:
        return False
    if s in _SHIPPING_LABELS:
        return True
    # 寄送方式旁常见提示文案不算取值标签以外的值过滤
    return False


def _cell_str(ws, row: int, col: int) -> str:
    return _normalize_text(ws.cell(row, col).value)


def _value_right_of_label(ws, row: int, label_col: int, max_col: int = 20) -> str:
    """取标签右侧第一个非空、且不是其他标签的单元格。"""
    for c in range(label_col + 1, max_col + 1):
        raw = ws.cell(row, c).value
        if raw is None or _normalize_text(raw) == "":
            continue
        if _is_shipping_label(raw):
            break
        text = _normalize_text(raw)
        # 跳过寄送方式旁的干冰填写说明（模板占位提示）
        if "干冰" in text and "路途" in text:
            continue
        return text
    return ""


def extract_transport_info(path: Path, sheet_name: str | None = None) -> dict[str, Any]:
    """
    从送样表第 2–3 行提取运输信息（兼容新旧标签名）。
    返回字段为空串表示未能提取。
    """
    kind, detected_sheet, _ = detect_brms_kind(path)
    sheet = sheet_name or detected_sheet
    wb = load_workbook(path, data_only=True)
    try:
        ws = wb[sheet] if sheet in wb.sheetnames else wb[wb.sheetnames[0]]
        label_map: dict[str, str] = {}
        for r in (2, 3):
            for c in range(1, min(21, ws.max_column + 1)):
                label = _cell_str(ws, r, c)
                if label not in _SHIPPING_LABELS:
                    continue
                val = _value_right_of_label(ws, r, c)
                # 同义标签合并时保留先取到的非空值
                if label not in label_map or (val and not label_map[label]):
                    label_map[label] = val

        sender_name = label_map.get("寄件人姓名") or label_map.get("送样方联系人姓名") or ""
        sender_phone = label_map.get("寄件人电话") or label_map.get("送样方联系电话") or ""
        sender_address = label_map.get("寄件人地址") or ""
        courier = label_map.get("快递公司") or ""
        tracking = label_map.get("快递单号") or label_map.get("单号") or ""
        ship_from_province = extract_province_from_address(sender_address)

        transport = {
            "样本寄出地址": ship_from_province,
            "寄件人姓名": sender_name,
            "寄件人电话": sender_phone,
            "寄件人地址": sender_address,
            "样本寄达区域": "深圳",
            "快递公司": courier,
            "快递单号": tracking,
        }
        # 样本寄达区域有默认值，不计入缺失；其余空则提示手动检查
        check_keys = ["样本寄出地址", "寄件人姓名", "寄件人电话", "寄件人地址", "快递公司", "快递单号"]
        missing = [k for k in check_keys if not _normalize_text(transport.get(k))]
        return {
            "transport": transport,
            "missing_fields": missing,
            "need_manual_check": bool(missing),
            "manual_check_hint": (
                "部分运输信息未能从送样表提取（已留空），请手动检查后在 BRMS 中填写。"
                if missing
                else ""
            ),
            "sample_kind": kind,
            "raw_labels": label_map,
        }
    finally:
        wb.close()


def normalize_solvent(value: Any) -> str:
    """将送样表「载液」映射为入库「溶剂」备选；无法匹配则默认纯水。"""
    text = _normalize_text(value)
    if not text:
        return DEFAULT_SOLVENT
    lower_map = {opt.lower(): opt for opt in SOLVENT_OPTIONS}
    hit = lower_map.get(text.lower())
    return hit if hit else DEFAULT_SOLVENT


def build_convert_guide(template: TemplateMeta, transport_info: dict[str, Any]) -> dict[str, Any]:
    tip = f"在BRMS系统中 样本相关信息 选择第{template.template_id}个模板上传样本信息"
    return {
        "brms_upload_tip": tip,
        "upload_check_reminder": UPLOAD_CHECK_REMINDER,
        "template_id": template.template_id,
        "template_file": template.file_name,
        "transport": transport_info.get("transport") or {},
        "missing_fields": transport_info.get("missing_fields") or [],
        "need_manual_check": bool(transport_info.get("need_manual_check")),
        "manual_check_hint": transport_info.get("manual_check_hint") or "",
    }


def load_source_rows(path: Path) -> tuple[str, list[str], list[dict[str, Any]], int]:
    """返回 sheet_name, headers, data_rows(已去示例), skipped_example_count。"""
    kind, sheet, header_row = detect_brms_kind(path)
    _, headers, rows = load_sheet_rows(path, sheet_name=sheet, header_row=header_row)
    data: list[dict[str, Any]] = []
    skipped = 0
    for row in rows:
        if _is_example_row(row):
            skipped += 1
            continue
        # 无客户样本名称则跳过
        if not _normalize_text(_source_get(row, "客户样本名称")):
            continue
        data.append(row)
    return sheet, headers, data, skipped


def analyze_source_file(path: Path) -> dict[str, Any]:
    sheet, headers, rows, skipped = load_source_rows(path)
    warnings: list[str] = []
    if not rows:
        warnings.append("未解析到有效样本行（示例行已自动跳过）")

    groups_map: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        ct = _normalize_text(_source_get(row, "样本容器类型"))
        cs = _normalize_spec(_normalize_text(_source_get(row, "样本容器规格")))
        st = _normalize_text(_source_get(row, "样本类型"))
        groups_map[(ct, cs, st)].append(row)

    groups: list[dict[str, Any]] = []
    all_matched: dict[str, TemplateMeta] = {}
    for (ct, cs, st), group_rows in groups_map.items():
        host = _normalize_text(_source_get(group_rows[0], "物种来源")) or None
        # 组内测序类型取众数，用于进一步收窄 DNA/RNA 子模板
        seq_counter: Counter[str] = Counter()
        for r in group_rows:
            seq = _normalize_text(_source_get(r, "测序类型"))
            if seq:
                seq_counter[seq] += 1
        seq_type = seq_counter.most_common(1)[0][0] if seq_counter else None
        matched = match_templates_for_row(ct, cs, st, host, seq_type=seq_type)
        for t in matched:
            all_matched[t.file_name] = t
        if not matched:
            warnings.append(
                f"未找到匹配模板：容器={ct or '空'}/{cs or '空'}，样本类型={st or '空'}（{len(group_rows)} 行）"
            )
        groups.append(
            {
                "container_type": ct,
                "container_spec": cs,
                "sample_type": st,
                "seq_type": seq_type or "",
                "row_count": len(group_rows),
                "matched_templates": [template_to_dict(t) for t in matched],
            }
        )

    # 按行数降序，便于前端优先展示主分组
    groups.sort(key=lambda g: g["row_count"], reverse=True)

    preview = []
    for row in rows[:20]:
        preview.append(
            {
                "客户样本名称": _source_get(row, "客户样本名称"),
                "样本容器类型": _source_get(row, "样本容器类型"),
                "样本容器规格": _source_get(row, "样本容器规格"),
                "样本类型": _source_get(row, "样本类型"),
                "体积": _source_get(row, "体积"),
                "物种来源": _source_get(row, "物种来源"),
            }
        )

    no_template_match = bool(rows) and len(all_matched) == 0
    if no_template_match:
        warnings.append(NO_TEMPLATE_HINT)

    unique_groups = [g for g in groups if len(g.get("matched_templates") or []) == 1]
    ambiguous_groups = [g for g in groups if len(g.get("matched_templates") or []) > 1]
    unmatched_groups = [g for g in groups if len(g.get("matched_templates") or []) == 0]
    can_auto_split = len(unique_groups) >= 1 and not no_template_match
    if len(groups) > 1:
        warnings.append(
            f"检测到 {len(groups)} 个样本分组；其中 {len(unique_groups)} 组可自动拆分转换"
            + (f"，{len(ambiguous_groups)} 组需手动确认模板" if ambiguous_groups else "")
            + (f"，{len(unmatched_groups)} 组无匹配" if unmatched_groups else "")
        )

    transport_info = extract_transport_info(path, sheet)

    return {
        "file_name": path.name,
        "sheet_name": sheet,
        "total_rows": len(rows),
        "skipped_example_rows": skipped,
        "groups": groups,
        "all_matched_templates": [template_to_dict(t) for t in all_matched.values()],
        "warnings": warnings,
        "preview_rows": preview,
        "no_template_match": no_template_match,
        "contact_admin": CONTACT_ADMIN_NAME if no_template_match else None,
        "contact_hint": NO_TEMPLATE_HINT if no_template_match else None,
        "transport_preview": transport_info.get("transport") or {},
        "can_auto_split": can_auto_split,
        "split_group_count": len(unique_groups),
        "ambiguous_group_count": len(ambiguous_groups),
        "unmatched_group_count": len(unmatched_groups),
    }


def _build_mapped_row(
    row: dict[str, Any],
    template: TemplateMeta,
    index: int,
) -> dict[str, Any]:
    sample_type = _normalize_text(_source_get(row, "样本类型")).upper()
    is_nucleic = sample_type in NUCLEIC_SAMPLE_TYPES or template.sample_type.upper() in ("DNA", "RNA")

    vol_ul = parse_volume_ul(_source_get(row, "体积"))
    conc = parse_concentration(_source_get(row, "浓度")) if is_nucleic else None
    total_ug = None
    if is_nucleic and conc is not None and vol_ul is not None:
        # ng/μl * μl = ng → μg
        total_ug = round(conc * vol_ul / 1000.0, 6)
    # 冻存管：总量无值时默认 100 μg
    if total_ug is None and "冻存管" in (template.container_type or ""):
        total_ug = 100

    plate, position = well_coords(index)

    mapped: dict[str, Any] = {
        "line_num": index + 1,
        "sample_name": _source_get(row, "客户样本名称"),
        "collection_time": format_collection_time(_source_get(row, "采集时间")),
        "volume_ul": vol_ul,
        "solvent": normalize_solvent(_source_get(row, "载液")),
        "rnase": "否",
        "test_method": "Qubit 3.0",
        "total_ug": total_ug,
        "concentration": conc,
        "od260_280": _source_get(row, "OD260/280"),
        "od260_230": _source_get(row, "OD260/230"),
        "hole_plate": plate,
        "hole_position": position,
        "remark": _source_get(row, "备注"),
        "species": _source_get(row, "物种来源"),
        "continent": "亚洲",
        "country": "中国",
        "province": _source_get(row, "采样地区"),
        "storage": _source_get(row, "样本存储条件"),
        "ext10": _source_get(row, "生境"),
    }
    return mapped


def _row_matches_template(row: dict[str, Any], template: TemplateMeta) -> bool:
    ct = _normalize_text(_source_get(row, "样本容器类型"))
    cs = _normalize_spec(_normalize_text(_source_get(row, "样本容器规格")))
    st = _normalize_text(_source_get(row, "样本类型"))
    if ct and not container_types_compatible(ct, template.container_type):
        return False
    if cs and _normalize_spec(template.container_spec) != cs:
        return False
    st_upper = st.upper()
    if st_upper in ("DNA", "RNA"):
        return template.sample_type.upper() == st_upper
    if st_upper == "核酸":
        return template.sample_type.upper() in ("DNA", "RNA")
    # 非核酸行不应写入 DNA/RNA 模板
    if template.sample_type.upper() in ("DNA", "RNA"):
        return False
    return True


def _write_inbound_bytes(template: TemplateMeta, selected: list[dict[str, Any]]) -> bytes:
    """将已筛选行写入对应入库模板，返回 xlsx 字节。"""
    wb = load_workbook(template.path)
    ws = wb[wb.sheetnames[0]]
    header_cells: list[tuple[int, str]] = []
    for col in range(1, ws.max_column + 1):
        val = ws.cell(2, col).value
        if val is None:
            continue
        name = str(val).strip()
        if name:
            header_cells.append((col, name))
    if ws.max_row > 2:
        ws.delete_rows(3, ws.max_row - 2)
    for i, row in enumerate(selected):
        mapped = _build_mapped_row(row, template, i)
        excel_row = i + 3
        for col, header_cn in header_cells:
            key = INBOUND_HEADER_MAP.get(header_cn)
            cell = ws.cell(excel_row, col)
            if key is None:
                if header_cn == "扩展10":
                    cell.value = mapped.get("ext10")
                continue
            cell.value = mapped.get(key)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _iter_source_groups(
    rows: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], list[dict[str, Any]], list[TemplateMeta]]]:
    """按容器/规格/样本类型分组，并匹配模板。返回 (group_meta, rows, matched_templates)。"""
    groups_map: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        ct = _normalize_text(_source_get(row, "样本容器类型"))
        cs = _normalize_spec(_normalize_text(_source_get(row, "样本容器规格")))
        st = _normalize_text(_source_get(row, "样本类型"))
        groups_map[(ct, cs, st)].append(row)

    out: list[tuple[dict[str, Any], list[dict[str, Any]], list[TemplateMeta]]] = []
    for (ct, cs, st), group_rows in groups_map.items():
        host = _normalize_text(_source_get(group_rows[0], "物种来源")) or None
        seq_counter: Counter[str] = Counter()
        for r in group_rows:
            seq = _normalize_text(_source_get(r, "测序类型"))
            if seq:
                seq_counter[seq] += 1
        seq_type = seq_counter.most_common(1)[0][0] if seq_counter else None
        matched = match_templates_for_row(ct, cs, st, host, seq_type=seq_type)
        meta = {
            "container_type": ct,
            "container_spec": cs,
            "sample_type": st,
            "seq_type": seq_type or "",
            "row_count": len(group_rows),
        }
        out.append((meta, group_rows, matched))
    out.sort(key=lambda x: x[0]["row_count"], reverse=True)
    return out


def convert_to_inbound(
    source_path: Path,
    template_file: str,
    *,
    only_matching_rows: bool = True,
) -> tuple[bytes, dict[str, Any]]:
    templates = {t.file_name: t for t in load_templates()}
    if template_file not in templates:
        raise FileNotFoundError(f"模板不存在: {template_file}")
    template = templates[template_file]

    sheet, headers, rows, skipped_example = load_source_rows(source_path)
    warnings: list[str] = []
    selected: list[dict[str, Any]] = []
    skipped = 0
    for row in rows:
        if only_matching_rows and not _row_matches_template(row, template):
            skipped += 1
            continue
        selected.append(row)

    if not selected:
        # 不硬生成空/不匹配结果
        raise ValueError(
            f"没有与所选模板匹配的样本行，请检查容器类型/规格与样本类型。{NO_TEMPLATE_HINT}"
        )

    if skipped:
        warnings.append(f"已跳过 {skipped} 行与模板不匹配的样本")

    content = _write_inbound_bytes(template, selected)

    transport_info = extract_transport_info(source_path, sheet)
    guide = build_convert_guide(template, transport_info)
    if guide.get("need_manual_check"):
        warnings.append(guide["manual_check_hint"])
    warnings.append(UPLOAD_CHECK_REMINDER)

    out_name = f"BRMS入库-{template.template_id}-{template.sample_type}-{len(selected)}条.xlsx"
    meta = {
        "template_file": template.file_name,
        "template_id": template.template_id,
        "output_file": out_name,
        "converted_rows": len(selected),
        "skipped_rows": skipped + skipped_example,
        "warnings": warnings,
        "sheet_name": sheet,
        "guide": guide,
    }
    return content, meta


def convert_split(source_path: Path) -> dict[str, Any]:
    """
    按样本分组自动拆分并分别转换。
    - 每组唯一匹配 1 个模板 → 生成一个入库表 + 指引
    - 0 个匹配 → 跳过并提示联系管理员
    - 多个候选 → 跳过并提示手动确认
    """
    sheet, _headers, rows, skipped_example = load_source_rows(source_path)
    if not rows:
        raise ValueError("未解析到有效样本行（示例行已自动跳过）")

    transport_info = extract_transport_info(source_path, sheet)
    groups = _iter_source_groups(rows)
    parts: list[dict[str, Any]] = []
    skipped_groups: list[dict[str, Any]] = []
    warnings: list[str] = []

    if skipped_example:
        warnings.append(f"已跳过示例行 {skipped_example} 行")

    for meta, group_rows, matched in groups:
        group_info = {
            **meta,
            "matched_templates": [template_to_dict(t) for t in matched],
        }
        if len(matched) == 0:
            skipped_groups.append(
                {
                    **group_info,
                    "reason": NO_TEMPLATE_HINT,
                }
            )
            warnings.append(
                f"分组 {meta['container_type']}/{meta['container_spec']}·{meta['sample_type']} "
                f"（{meta['row_count']} 行）无匹配模板，已跳过。{NO_TEMPLATE_HINT}"
            )
            continue
        if len(matched) > 1:
            skipped_groups.append(
                {
                    **group_info,
                    "reason": "该分组匹配到多个入库模板，请手动确认后单独转换",
                }
            )
            warnings.append(
                f"分组 {meta['container_type']}/{meta['container_spec']}·{meta['sample_type']} "
                f"（{meta['row_count']} 行）有 {len(matched)} 个候选模板，已跳过，请手动选择后转换"
            )
            continue

        template = matched[0]
        content = _write_inbound_bytes(template, group_rows)
        guide = build_convert_guide(template, transport_info)
        out_name = (
            f"BRMS入库-{template.template_id}-{template.sample_type}-"
            f"{meta['container_type']}{meta['container_spec']}-{len(group_rows)}条.xlsx"
        )
        # 文件名中的特殊字符清理
        out_name = out_name.replace("/", "-").replace("\\", "-")
        parts.append(
            {
                "template_file": template.file_name,
                "template_id": template.template_id,
                "output_file": out_name,
                "converted_rows": len(group_rows),
                "group": {
                    "container_type": meta["container_type"],
                    "container_spec": meta["container_spec"],
                    "sample_type": meta["sample_type"],
                    "seq_type": meta["seq_type"],
                    "row_count": meta["row_count"],
                },
                "content_base64": base64.b64encode(content).decode("ascii"),
                "guide": guide,
                "sample_names": [
                    _normalize_text(_source_get(r, "客户样本名称")) for r in group_rows[:8]
                ],
            }
        )

    if not parts:
        if skipped_groups and all(len(g.get("matched_templates") or []) == 0 for g in skipped_groups):
            raise ValueError(NO_TEMPLATE_HINT)
        raise ValueError(
            "未能自动拆分生成入库表：存在分组无唯一匹配模板，请手动确认候选模板后转换，或联系管理员「郭金旦」。"
        )

    # 打包 zip，便于一次下载
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for part in parts:
            zf.writestr(part["output_file"], base64.b64decode(part["content_base64"]))
    zip_name = f"BRMS入库拆分-{len(parts)}个模板.zip"

    need_manual = bool(transport_info.get("need_manual_check"))
    if need_manual and transport_info.get("manual_check_hint"):
        warnings.append(transport_info["manual_check_hint"])
    warnings.append(UPLOAD_CHECK_REMINDER)

    return {
        "sheet_name": sheet,
        "total_rows": len(rows),
        "part_count": len(parts),
        "parts": parts,
        "skipped_groups": skipped_groups,
        "warnings": warnings,
        "zip_file": zip_name,
        "zip_base64": base64.b64encode(zip_buf.getvalue()).decode("ascii"),
        "transport": transport_info.get("transport") or {},
        "need_manual_check": need_manual,
        "manual_check_hint": transport_info.get("manual_check_hint") or "",
        "upload_check_reminder": UPLOAD_CHECK_REMINDER,
    }


def get_template(file_name: str) -> TemplateMeta | None:
    for t in load_templates():
        if t.file_name == file_name:
            return t
    return None
