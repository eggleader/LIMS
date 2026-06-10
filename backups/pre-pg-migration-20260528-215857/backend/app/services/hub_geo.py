"""BRMS 地理/宿主统计：省份解析与聚合。"""

from __future__ import annotations

from collections import Counter

UNKNOWN = "unknown"

# 按名称长度降序匹配，避免「吉林」误匹配「吉林市」前先匹配长名
_PROVINCES: list[tuple[str, str]] = [
    ("内蒙古自治区", "内蒙古"),
    ("广西壮族自治区", "广西"),
    ("西藏自治区", "西藏"),
    ("宁夏回族自治区", "宁夏"),
    ("新疆维吾尔自治区", "新疆"),
    ("香港特别行政区", "香港"),
    ("澳门特别行政区", "澳门"),
    ("黑龙江省", "黑龙江"),
    ("吉林省", "吉林"),
    ("辽宁省", "辽宁"),
    ("河北省", "河北"),
    ("山西省", "山西"),
    ("江苏省", "江苏"),
    ("浙江省", "浙江"),
    ("安徽省", "安徽"),
    ("福建省", "福建"),
    ("江西省", "江西"),
    ("山东省", "山东"),
    ("河南省", "河南"),
    ("湖北省", "湖北"),
    ("湖南省", "湖南"),
    ("广东省", "广东"),
    ("海南省", "海南"),
    ("四川省", "四川"),
    ("贵州省", "贵州"),
    ("云南省", "云南"),
    ("陕西省", "陕西"),
    ("甘肃省", "甘肃"),
    ("青海省", "青海"),
    ("台湾省", "台湾"),
    ("北京市", "北京"),
    ("天津市", "天津"),
    ("上海市", "上海"),
    ("重庆市", "重庆"),
    # 简称（无省/市后缀）
    ("内蒙古", "内蒙古"),
    ("广西", "广西"),
    ("西藏", "西藏"),
    ("宁夏", "宁夏"),
    ("新疆", "新疆"),
    ("香港", "香港"),
    ("澳门", "澳门"),
    ("黑龙江", "黑龙江"),
    ("吉林", "吉林"),
    ("辽宁", "辽宁"),
    ("河北", "河北"),
    ("山西", "山西"),
    ("江苏", "江苏"),
    ("浙江", "浙江"),
    ("安徽", "安徽"),
    ("福建", "福建"),
    ("江西", "江西"),
    ("山东", "山东"),
    ("河南", "河南"),
    ("湖北", "湖北"),
    ("湖南", "湖南"),
    ("广东", "广东"),
    ("海南", "海南"),
    ("四川", "四川"),
    ("贵州", "贵州"),
    ("云南", "云南"),
    ("陕西", "陕西"),
    ("甘肃", "甘肃"),
    ("青海", "青海"),
    ("台湾", "台湾"),
    ("北京", "北京"),
    ("天津", "天津"),
    ("上海", "上海"),
    ("重庆", "重庆"),
]
_PROVINCE_KEYS = sorted(_PROVINCES, key=lambda x: len(x[0]), reverse=True)


def normalize_host(host: str | None) -> str:
    if host is None:
        return UNKNOWN
    s = str(host).strip()
    if not s or s.lower() in ("null", "none", "na", "n/a", "-", "—", "/"):
        return UNKNOWN
    return s


def region_to_province(region: str | None) -> str:
    if region is None:
        return UNKNOWN
    s = str(region).strip()
    if not s or s.lower() in ("null", "none", "na", "n/a", "-", "—", "/"):
        return UNKNOWN
    for key, label in _PROVINCE_KEYS:
        if key in s:
            return label
    return UNKNOWN


def aggregate_sample_kind(rows: list[tuple[str | None]]) -> list[dict]:
    counter: Counter[str] = Counter()
    for (kind,) in rows:
        k = (kind or "").strip().lower()
        if k == "nucleic":
            counter["核酸"] += 1
        elif k == "raw":
            counter["非核酸"] += 1
        else:
            counter["unknown"] += 1
    order = {"核酸": 0, "非核酸": 1, "unknown": 2}
    items = sorted(counter.items(), key=lambda x: (order.get(x[0], 9), -x[1]))
    return [{"name": name, "count": cnt} for name, cnt in items]


def aggregate_brms_host_geo(
    rows: list[tuple[str | None, str | None]],
) -> tuple[list[dict], list[dict]]:
    host_counter: Counter[str] = Counter()
    province_counter: Counter[str] = Counter()
    for host, region in rows:
        host_counter[normalize_host(host)] += 1
        province_counter[region_to_province(region)] += 1

    def _to_list(c: Counter[str], limit: int = 20) -> list[dict]:
        items = sorted(c.items(), key=lambda x: (-x[1], x[0]))
        return [{"name": k, "count": v} for k, v in items[:limit]]

    return _to_list(host_counter), _to_list(province_counter)
