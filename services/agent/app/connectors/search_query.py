from __future__ import annotations

import re

from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.search_constraints import mentions_brand

_CATEGORY_VI_QUERY: dict[str, str] = {
    "outerwear": "áo khoác",
    "tops": "áo thun sơ mi",
    "bottoms": "quần dài",
    "dresses": "váy đầm",
    "shoes": "giày",
    "bags": "túi xách",
    "accessories": "phụ kiện thời trang",
}

_COLOR_VI_QUERY: dict[str, str] = {
    "black": "đen",
    "white": "trắng",
    "red": "đỏ",
    "blue": "xanh",
    "navy": "xanh navy",
    "beige": "be",
    "cream": "kem",
    "brown": "nâu",
    "gray": "xám",
    "grey": "xám",
    "olive": "rêu",
    "green": "xanh lá",
    "pink": "hồng",
}


def build_live_product_query(intent: ParsedIntent, *, keyword_limit: int = 1) -> str:
    """Translate an intent into a storefront query, keeping its product and brand together."""
    terms = [
        re.sub(r"^(?:local brand|brand|thương hiệu)(?:\s+|$)", "", word.strip(), flags=re.I)
        for word in intent.keywords_vi
    ]
    terms = [term for term in terms if term]
    concise = [term for term in terms if len(term.split()) <= 5]
    parts: list[str] = []
    for term in concise or terms[:1]:
        normalized = f" {normalize_vi(term)} "
        if not any(normalized in f" {normalize_vi(part)} " for part in parts):
            parts.append(term)
        if len(parts) >= keyword_limit:
            break
    if not parts:
        parts.append(_CATEGORY_VI_QUERY.get(intent.category or "", "") or intent.raw_query.strip())

    def includes(value: str) -> bool:
        return f" {normalize_vi(value)} " in f" {normalize_vi(' '.join(parts))} "

    if intent.brand and not mentions_brand(" ".join(parts), intent.brand):
        parts.append(intent.brand)
    gender = {"male": "nam", "female": "nữ"}.get(intent.gender or "")
    if gender and not includes(gender):
        parts.append(gender)
    color = _COLOR_VI_QUERY.get(intent.color or "")
    if color and not includes(color):
        parts.append(color)
    return " ".join(parts).strip()
