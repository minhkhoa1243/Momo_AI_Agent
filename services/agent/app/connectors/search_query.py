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


_MARKETPLACE_CLAUSE_RE = re.compile(
    r"\b(?:(?:khong|không)\s+(?:(?:lay|lấy|tim|tìm|mua)\s+)?(?:(?:tren|trên|o|ở)\s+)?|"
    r"(?:tru|trừ|without|exclude|no|chi|chỉ(?:\s+(?:tim|tìm))?(?:\s+(?:tren|trên|o|ở))?|tren|trên|o|ở|on|from|only)\s+)?"
    r"(?:tik\s*tok\s*shop|tiktokshop|tiktok|tik\s*tok|shopee|lazada|lzd|tiki|local\s*brands?|localbrand|localbrands)\b",
    re.IGNORECASE,
)


def strip_marketplace_terms(text: str) -> str:
    """Remove marketplace/platform names (and attached prepositions) from a product search query."""
    cleaned = _MARKETPLACE_CLAUSE_RE.sub(" ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip(" ,.-/|+")


def build_live_product_query(intent: ParsedIntent, *, keyword_limit: int = 1) -> str:
    """Translate an intent into a storefront query, keeping its product and brand together."""
    terms = [
        strip_marketplace_terms(
            re.sub(r"^(?:local brand|brand|thương hiệu)(?:\s+|$)", "", word.strip(), flags=re.I)
        )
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
        fallback = _CATEGORY_VI_QUERY.get(intent.category or "", "") or strip_marketplace_terms(intent.raw_query)
        if fallback:
            parts.append(fallback)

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
