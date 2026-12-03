from __future__ import annotations

import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

# The same amount syntax is used for query bounds and for connector prices.
_AMOUNTS = {"k": 1000, "nghin": 1000, "ngan": 1000, "tr": 1000000, "trieu": 1000000, "m": 1000000, "million": 1000000}
_CURRENCY = r"(?:vnd|vndong|dong|d)"
_UNITS = r"million|trieu|nghin|ngan|dong|vnd|tr|k|m|d"
_GROUPED = r"\d{1,3}(?:[., ]\d{3})+"
_AMOUNT = rf"(?:{_GROUPED}|\d+(?:[.,]\d+)?)"
_MONEY = rf"({_AMOUNT})\s*({_UNITS})(?!\w)"
_SINGLE_VND = re.compile(rf"(?:({_CURRENCY})\s*)?({_AMOUNT})(?:\s*({_UNITS}))?")
_GROUPED_VND = rf"(?:{_GROUPED})(?![\d.,])"
_SHORTHAND = re.compile(r"\b(\d+)\s*(trieu|tr|m)\s*(\d{1,2})\b")
_MAX_PRICE = r"(?:\b(?:duoi|under|below|up to|toi da|khong qua|ngan sach|budget|max|tam|khoang)\b|<=?|≤)"
_MIN_PRICE = r"(?:\b(?:tren|over|above|tu|from|at least|toi thieu|min)\b|>=?|≥)"
_RANGE_SEPARATOR = r"(?:den|toi|to|[-–—~])"


def fold_text(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)).lower().strip()


def _money_text(value: str) -> str:
    folded = fold_text(value.replace("₫", "d"))
    return _SHORTHAND.sub(lambda m: f"{m[1]}.{m[3]}{m[2]}", folded)


def _amount_vnd(number: str, unit: str = "") -> int:
    number = number.strip()
    if not re.fullmatch(_AMOUNT, number) or len(number) > 30:
        return 0
    if unit not in _AMOUNTS and re.fullmatch(_GROUPED, number):
        number = re.sub(r"\D", "", number)
    try:
        amount = Decimal(number.replace(",", ".")) * _AMOUNTS.get(unit, 1)
        result = int(amount) if amount == amount.to_integral_value() else 0
    except (InvalidOperation, ValueError):
        return 0
    return result if 0 < result <= 1_000_000_000_000 else 0


def _single_vnd(value: str, share_unit: str = "") -> int:
    match = _SINGLE_VND.fullmatch(value.strip())
    if not match:
        return 0
    unit = match[3] or match[1]
    if not unit and share_unit and re.fullmatch(r"\d{1,3}(?:[.,]\d{1,2})?", match[2]):
        unit = share_unit
    return _amount_vnd(match[2], unit or "")


def parse_vnd_price(value: object) -> int:
    """Parse a VND offer or a two-price variant range. Zero means absent or invalid."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value) if 0 < value <= 1_000_000_000_000 and math.isfinite(value) and int(value) == value else 0
    if not isinstance(value, str):
        return 0
    parts = re.split(r"\s*(?:\b(?:den|toi|to)\b|[-–—~])\s*", _money_text(value))
    if len(parts) == 1:
        return _single_vnd(parts[0])
    if len(parts) == 2:
        last = _SINGLE_VND.fullmatch(parts[1])
        first = _SINGLE_VND.fullmatch(parts[0])
        if not first or not last:
            return 0
        low = _single_vnd(parts[0], last[3] or "")
        high = _single_vnd(parts[1], first[3] or "")
        return min(low, high) if low and high else 0
    return 0


def price_bounds(message: str) -> tuple[int | None, int | None]:
    text = _money_text(message)
    # Allow the lower bound to omit a currency unit when the upper bound has one.
    range_price = re.search(rf"(?<![\w.,])({_AMOUNT})(?:\s*({_UNITS})(?!\w))?\s*{_RANGE_SEPARATOR}\s*{_MONEY}", text)
    if range_price:
        low = _amount_vnd(range_price[1], range_price[2] or range_price[4])
        high = _amount_vnd(range_price[3], range_price[4])
        if low and high:
            return min(low, high), max(low, high)
    # Both ends may omit currency when they contain complete VND amounts.
    bare_range = re.search(rf"(?<![\w.,])({_AMOUNT})\s*{_RANGE_SEPARATOR}\s*({_AMOUNT})(?![\w.,])", text)
    if bare_range:
        left, right = (_amount_vnd(bare_range[i]) for i in (1, 2))
        if left >= 1000 and right >= 1000:
            return min(left, right), max(left, right)
    bound = rf"({_AMOUNT})(?:\s*({_UNITS})(?!\w))?(?![\w.,])"

    def value(prefix: str) -> int | None:
        m = re.search(rf"{prefix}\s*{bound}", text)
        if not m:
            return None
        vnd = _amount_vnd(m[1], m[2] or "")
        return vnd if m[2] and vnd or vnd >= 1000 else None

    low, high = value(_MIN_PRICE), value(_MAX_PRICE)
    if low is None and high is None:
        suffix = re.search(rf"(?<![\w.,]){_MONEY}\s+(tro len|tro xuong|or more|or less)\b", text)
        if suffix and (amount := _amount_vnd(suffix[1], suffix[2])):
            return (amount, None) if suffix[3] in {"tro len", "or more"} else (None, amount)
        m = re.search(rf"(?<![\w.,]){_MONEY}", text)
        if m and (amount := _amount_vnd(m[1], m[2])) >= 20_000:
            high = amount
    return low, high


def without_vnd_amounts(text: str) -> str:
    units = r"(?:million|triệu|trieu|nghìn|nghin|ngàn|ngan|đồng|dong|vnđ|vnd|tr|k|m|đ|₫)"
    pattern = rf"(?<![\w.,])(?:\d+\s*(?:tr|m)\s*\d{{1,2}}|{_AMOUNT}\s*{units})(?!\w)"
    return re.sub(pattern, " ", text, flags=re.I)


def words(text: str) -> list[str]:
    # Treat an apostrophe within a name as part of the word (Biti's -> bitis).
    return re.findall(r"[a-z0-9]+", fold_text(text).replace("'", "").replace("’", ""))


_STORE_SUFFIX = re.compile(
    r"\s+(?:official store|official shop|official|flagship store|flagship|mall|store|shop|viet nam|vietnam|vn)$"
)


def brand_key(text: str) -> str:
    normalized = " ".join(words(text))
    while match := _STORE_SUFFIX.search(normalized):
        normalized = normalized[: match.start()]
    return normalized.replace(" ", "")


def mentions_brand(text: str, brand: str) -> bool:
    key = brand_key(brand)
    if not key:
        return False
    tokens = words(text)
    for start in range(len(tokens)):
        joined = ""
        for token in tokens[start : start + min(len(key), 6)]:
            joined += token
            if joined == key:
                return True
            if len(joined) >= len(key):
                break
    return False


def brand_evidence(requested: str, *, brand: str = "", title: str = "", shop: str = "", url: str = "") -> float:
    key = brand_key(requested)
    if not key:
        return 0.0
    actual = brand_key(brand)
    if actual:
        return 1.0 if actual == key else 0.0
    if brand_key(shop) == key:
        return 0.95
    try:
        parsed = urlsplit(url)
        labels = [label for label in (parsed.hostname or "").lower().split(".")[:-1] if label != "www"]
        if any(brand_key(label) == key for label in labels):
            return 0.95
        if len(labels) > 1 and brand_key(" ".join(labels)) == key:
            return 0.9
        slug = parsed.path
    except ValueError:
        slug = ""
    short_labels = " ".join(re.findall(r"\b[A-Z0-9][A-Z0-9&'-]+\b", title))
    if mentions_brand(title if len(key) >= 3 else short_labels, requested):
        return 0.82
    if len(key) >= 4 and (mentions_brand(shop, requested) or mentions_brand(slug, requested)):
        return 0.76
    return 0.0


_SCOPE_PATTERNS = {
    "shorts": r"quan (?:dui|ngan|shorts?|kaki (?:ngan|shorts?)|jean(?:s)? (?:ngan|shorts?))|shorts|short jeans?|jorts?",
    "trousers": r"quan (?:dai|tay|au|ong (?:rong|suong|con)|jean(?:s)? dai|kaki dai)|(?:long|dress|cargo) pants|trousers|(?:straight|wide|tailored|slim) (?:leg )?jeans",
    "tops": r"ao (?:thun|phong|polo|so mi)|t shirts?|tee shirts?|tees?|polo(?: shirts?)?|dress shirts?",
    "outerwear": r"ao (?:khoac|blazer|vest)|jackets?|blazers?|bomber(?: jackets?)?|trench coats?|coats?",
    "loafers": r"giay luoi|loafers?|moccasins?",
    "sneakers": r"giay (?:the thao|chay bo)|sneakers?|trainers?|running shoes?",
    "boots": r"bot|giay boot(?:s)?|boots?|chelsea boots?",
}
_SCOPE_PATTERN = re.compile("|".join(rf"(?P<{name}>\b(?:{pat})\b)" for name, pat in _SCOPE_PATTERNS.items()))
_SCOPE_FAMILY = {
    "shorts": "bottoms",
    "trousers": "bottoms",
    "tops": "tops",
    "outerwear": "outerwear",
    "loafers": "shoes",
    "sneakers": "shoes",
    "boots": "shoes",
}
_EXCLUSIONS = {
    "shorts": {"trousers"},
    "trousers": {"shorts"},
    "tops": {"outerwear"},
    "outerwear": {"tops"},
    "loafers": {"sneakers", "boots"},
    "sneakers": {"loafers", "boots"},
    "boots": {"loafers", "sneakers"},
}


def _product_text(text: str) -> str:
    # đũi is a fabric. Folding it to "dui" would turn linen trousers into shorts.
    return " ".join(words(re.sub(r"\bđũi\b", "linen", text, flags=re.I)))


def _primary_garment(text: str) -> str | None:
    head = re.split(r"\b(?:giong nhu|giong|nhu|like|free gift|tang kem)\b", _product_text(text), maxsplit=1)[0]
    match = _SCOPE_PATTERN.search(head)
    if not match:
        return None
    # "quần ống rộng dáng short" can describe shorts; an explicit long garment cannot.
    if match[0].startswith("quan ong ") and re.search(r"\b(?:shorts?|dui|ngan)\b", head[match.end() :]):
        return "shorts"
    return match.lastgroup


def matches_garment_scope(query: str, title: str, category: str) -> bool:
    target = _primary_garment(query)
    if target is None or _SCOPE_FAMILY[target] != category:
        return True
    actual = _primary_garment(title)
    if actual in _EXCLUSIONS[target]:
        return False
    if target in {"shorts", "loafers", "sneakers", "boots"}:
        return actual == target
    return True
