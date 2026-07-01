"""根据 BRMS 物种名称推测 taxonomic class（纲）。"""

from __future__ import annotations

# 拉丁/英文属名 → 纲
_LATIN_MAMMAL_GENERA = (
    "myotis",
    "rhinolophus",
    "murina",
    "miniopterus",
    "chiroptera",
    "hipposideros",
    "pteropus",
    "rousettus",
)

# 中文关键词 → 纲（按优先级匹配）
_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("哺乳纲", ("人", "鼠", "家鼠", "沙鼠", "子午沙鼠", "bat", "蝙蝠")),
    ("鸟纲", ("鸟", "候鸟", "苍鹭", "䴙", "禽", "鸭", "鸡", "鹅", "鸽")),
    ("昆虫纲", ("蚊", "库蚊", "按蚊", "伊蚊", "蠓", "蚋", "锥蝽", "蚤", "蝇")),
    ("蛛形纲", ("螨", "恙螨", "羌螨", "蜱", "蜘蛛")),
    ("腹足纲", ("螺", "坚螺", "玛瑙螺", "福寿螺", "钉螺")),
    ("线虫动物门", ("线虫",)),
    ("环境/其他", ("环境", "暴毙动物", "未知")),
]


def infer_taxonomic_class(host_species: str | None) -> str:
    """推测物种所属纲；无法识别时返回「未分类」。"""
    if not host_species:
        return "未分类"
    name = str(host_species).strip()
    if not name:
        return "未分类"

    lower = name.lower()
    for genus in _LATIN_MAMMAL_GENERA:
        if genus in lower:
            return "哺乳纲"

    for tax_class, keywords in _RULES:
        if tax_class == "环境/其他":
            continue
        for kw in keywords:
            if kw in name or kw.lower() in lower:
                return tax_class

    if name in ("环境", "暴毙动物"):
        return "未分类"

    return "未分类"
