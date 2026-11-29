from __future__ import annotations

import re
from typing import Any

from app.providers.database import normalize_vi
from app.providers.llm import LLMProvider, TokenUsage
from app.schemas.chat import UserProfileContext
from app.schemas.intent import ChipType, ClarifyQuestion, ParsedIntent
from app.schemas.product import ProductSource

INTENT_SYSTEM_PROMPT = """You are the shopping intent parser for MOMO AI Agent (Vietnamese + English fashion assistant).
Convert the user's message into a structured ParsedIntent JSON.
Rules:
1. Map category strictly to one of: tops, bottoms, outerwear, dresses, shoes, bags, accessories (or null if whole outfit).
2. Normalize colors to English canonical names: black, white, olive, beige, grey, brown, blue, navy, red, pink, green.
3. Extract price_min / price_max in VND integers ('500k' -> 500000, '1 triệu' -> 1000000).
4. Map chips:
   - cheapest: 'rẻ thôi', 'tiết kiệm', 'giá rẻ', 'cheap'
   - premium: 'cao cấp', 'xịn', 'hàng hiệu', 'chính hãng', 'premium'
   - top_rated: 'đánh giá cao', 'review tốt', 'uy tín', 'top rated'
   - best_selling: 'bán chạy', 'nhiều người mua', 'hot', 'best selling'
5. Ask one concise question when a vague request lacks gender and budget, or a gendered item lacks gender. Skip this if the user is already answering a clarification.
6. Preserve the previous product and filters on a follow-up ('rẻ hơn chút', 'màu đen thôi', 'chỉ xem Tiki') or a short answer to a clarification.
"""

CATEGORY_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("outerwear", ("bomber", "ao khoac", "jacket", "hoodie", "blazer", "cardigan", "coat", "mang to")),
    ("dresses", ("vay midi", "dress", "vay di tiec", "vay lien")),
    (
        "bottoms",
        (
            "chan vay",
            "skirt",
            "quan jean",
            "quan tay",
            "quan cargo",
            "quan short",
            "quan kaki",
            "quan",
            "jeans",
            "trouser",
            "pants",
        ),
    ),
    ("shoes", ("giay", "sneaker", "loafer", "boots", "boot", "sandal", "dep", "shoe")),
    ("bags", ("tui", "tote", "balo", "backpack", "crossbody", "bag")),
    ("accessories", ("kinh mat", "kinh", "mu luoi trai", "mu", "non", "that lung", "belt", "sunglass", "cap", "hat")),
    ("tops", ("ao thun", "ao so mi", "so mi", "ao polo", "polo", "ao phong", "t-shirt", "shirt", "tee", "top")),
]

COLOR_MAP: list[tuple[str, tuple[str, ...]]] = [
    ("olive", ("mau reu", "reu", "olive", "xanh reu")),
    ("navy", ("xanh navy", "navy", "xanh than")),
    ("beige", ("mau be", "mau kem", "kem", "beige", "cream")),
    ("black", ("mau den", "den", "black")),
    ("white", ("mau trang", "trang", "white")),
    ("grey", ("mau xam", "xam", "ghi", "grey", "gray")),
    ("brown", ("mau nau", "nau", "brown")),
    ("blue", ("xanh dam", "xanh duong", "mau xanh", "blue", "xanh")),
    ("red", ("mau do", "red")),
    ("pink", ("mau hong", "hong", "pink")),
]

MATERIAL_MAP: list[tuple[str, tuple[str, ...]]] = [
    ("cotton", ("cotton",)),
    ("linen", ("linen", "vai dui", "dui")),
    ("denim", ("denim", "bo")),
    ("leather", ("da ", "da nam", "da nu", "leather")),
    ("fleece", ("ni bong", "ni")),
    ("wool", ("len", "wool")),
    ("khaki", ("kaki", "khaki")),
    ("canvas", ("canvas",)),
]

BRANDS = (
    "Coolmate",
    "Levents",
    "DirtyCoins",
    "Degrey",
    "Swe",
    "Routine",
    "Uniqlo",
    "Nike",
    "Adidas",
    "Ananas",
    "Biti's",
    "Pedro",
)

SOURCE_KEYWORDS: dict[ProductSource, tuple[str, ...]] = {
    ProductSource.SHOPEE: ("shopee",),
    ProductSource.LAZADA: ("lazada",),
    ProductSource.TIKI: ("tiki",),
    ProductSource.TIKTOK_SHOP: ("tiktok shop", "tiktok"),
    ProductSource.LOCAL_BRAND: ("local brand",),
}

REFINEMENT_HINTS = ("re hon", "cheaper", "mau ", "thoi", "doi sang", "duoi ", "chi ", "only ", "khong lay", "them ")
GENDERED_CATEGORIES = {"tops", "bottoms", "outerwear", "shoes"}
GENDER_PATTERN = r"\b(unisex|nam|men|male|nu|women|female)\b"
MONEY_PATTERN = r"(\d+(?:[.,]\d+)?)\s*(trieu|million|nghin|ngan|tr|k|m)\b"


def _parse_money_token(num_str: str, unit: str) -> int:
    val = float(num_str.replace(",", "."))
    u = unit.lower().strip()
    if u in ("tr", "trieu", "m", "million"):
        return int(round(val * 1_000_000))
    if u in ("k", "nghin", "ngan"):
        return int(round(val * 1_000))
    return int(round(val))


def _extract_prices(norm_text: str) -> tuple[int | None, int | None]:
    # Range: "300k den 600k" / "300k - 600k" / "from 300k to 600k"
    range_match = re.search(
        rf"{MONEY_PATTERN}\s*(?:den|toi|to|[-–—~])\s*{MONEY_PATTERN}",
        norm_text,
    )
    if range_match:
        pmin = _parse_money_token(range_match.group(1), range_match.group(2))
        pmax = _parse_money_token(range_match.group(3), range_match.group(4))
        return min(pmin, pmax), max(pmin, pmax)

    # Max price: "duoi 500k", "under 500k", "< 500k", "toi da 1 trieu"
    max_match = re.search(
        rf"(?:\b(?:duoi|under|toi da|max|tam|khoang)\b|<=?)\s*{MONEY_PATTERN}",
        norm_text,
    )
    if max_match:
        return None, _parse_money_token(max_match.group(1), max_match.group(2))

    # Min price: "tren 500k", "over 500k"
    min_match = re.search(rf"(?:\b(?:tren|over|tu)\b|>=?)\s*{MONEY_PATTERN}", norm_text)
    if min_match:
        return _parse_money_token(min_match.group(1), min_match.group(2)), None

    return None, None


class IntentParser:
    """B6: Parses VN/EN natural language shopping queries into ParsedIntent JSON."""

    def __init__(self, llm: LLMProvider):
        self._llm = llm

    async def parse(
        self,
        message: str,
        locale: str = "vi",
        ui_chips: list[ChipType] | None = None,
        ui_price_min: int | None = None,
        ui_price_max: int | None = None,
        ui_sources: list[ProductSource] | None = None,
        previous_intent: dict[str, Any] | None = None,
        profile: UserProfileContext | None = None,
    ) -> tuple[ParsedIntent, TokenUsage]:
        # 1. Try LLM Structured Output if Gemini is configured
        prompt = (
            f"User message ({locale}): {message}\n"
            f"Previous intent: {previous_intent}\n"
            f"User profile: {profile.model_dump() if profile else None}\n"
        )
        llm_intent, usage = await self._llm.generate_structured(
            prompt=prompt,
            response_model=ParsedIntent,
            system_instruction=INTENT_SYSTEM_PROMPT,
            temperature=0.0,
        )

        # 2. Deterministic rule parser (used in local zero-key mode OR to guard/enrich LLM output)
        rule_intent = self.parse_deterministic(
            message=message,
            locale=locale,
            previous_intent=previous_intent,
            profile=profile,
        )

        intent = llm_intent or rule_intent
        if llm_intent is not None:
            intent.locale = locale
            for field in ("price_min", "price_max", "include_sources", "exclude_sources"):
                value = getattr(rule_intent, field)
                if value is not None and (rule_intent.is_refinement or value != []):
                    setattr(intent, field, value)
            if rule_intent.is_refinement:
                intent.is_refinement = True
                intent.category = rule_intent.category or intent.category
                if previous_intent and previous_intent.get("needs_clarification"):
                    intent.needs_clarification = rule_intent.needs_clarification
                    intent.clarify = rule_intent.clarify
            if rule_intent.clarify and (rule_intent.clarify.reason != "missing_gender" or not intent.gender):
                intent.needs_clarification = True
                intent.clarify = rule_intent.clarify
            if not intent.keywords_vi:
                intent.keywords_vi = rule_intent.keywords_vi

        # 3. Apply explicit UI overrides (chips, price slider, source checkboxes)
        if ui_chips:
            intent.chips = list(intent.chips) + list(ui_chips)
            intent = intent.model_copy(update={"chips": intent.chips})
            intent = ParsedIntent.model_validate(intent.model_dump())
        if ui_price_min is not None:
            intent.price_min = ui_price_min
        if ui_price_max is not None:
            intent.price_max = ui_price_max
        if ui_sources:
            intent.include_sources = list(ui_sources)

        return intent, usage

    def parse_deterministic(
        self,
        message: str,
        locale: str = "vi",
        previous_intent: dict[str, Any] | None = None,
        profile: UserProfileContext | None = None,
    ) -> ParsedIntent:
        norm = f" {normalize_vi(message)} "
        category = None
        for cat, patterns in CATEGORY_PATTERNS:
            if any(re.search(rf"\b{re.escape(p)}s?\b", norm) for p in patterns):
                category = cat
                break
        if category is None and re.search(r"\b(?:dam(?!\s+cuoi\b)|vay)\b", norm):
            category = "dresses"

        price_min, price_max = _extract_prices(norm)
        gender_match = re.search(GENDER_PATTERN, norm)
        answers_clarification = (
            previous_intent
            and previous_intent.get("needs_clarification")
            and category is None
            and (gender_match or price_min is not None or price_max is not None)
        )
        is_refinement = bool(
            previous_intent
            and (
                answers_clarification
                or (category is None and len(message.split()) <= 6 and any(h in norm for h in REFINEMENT_HINTS))
            )
        )
        base = previous_intent if is_refinement and previous_intent else {}
        category = category or base.get("category")

        # Gender
        gender = base.get("gender")
        if gender_match:
            word = gender_match.group()
            gender = "unisex" if word == "unisex" else "male" if word in ("nam", "men", "male") else "female"
        elif not gender and profile and profile.gender:
            gender = profile.gender

        # Color
        color = base.get("color")
        for canonical_color, patterns in COLOR_MAP:
            if any(re.search(rf"\b{re.escape(p)}\b", norm) for p in patterns):
                color = canonical_color
                break
        if re.search(r"\bđỏ\b", message, re.IGNORECASE):
            color = "red"

        # Material
        material = base.get("material")
        for mat, patterns in MATERIAL_MAP:
            if any(p in norm for p in patterns):
                material = mat
                break

        # Brand
        brand = base.get("brand")
        for b in BRANDS:
            if normalize_vi(b) in norm:
                brand = b
                break

        # Prices
        explicit_max = price_max is not None
        if price_min is None:
            price_min = base.get("price_min")
        if price_max is None:
            price_max = base.get("price_max")
        if is_refinement and not explicit_max and any(k in norm for k in ("re hon", "cheaper")) and price_max:
            price_max = int(round(price_max * 0.85))
        if price_min is not None and price_max is not None and price_min > price_max and is_refinement:
            price_min = None

        # Chips
        chips: list[ChipType] = [ChipType(c) for c in base.get("chips", [])]
        if any(k in norm for k in ("re thoi", "tiet kiem", "gia re", "re hon", "cheapest", "cheap")):
            chips.append(ChipType.CHEAPEST)
        if any(k in norm for k in ("cao cap", "xin", "hang hieu", "chinh hang", "premium", "luxury")):
            chips.append(ChipType.PREMIUM)
        if any(k in norm for k in ("danh gia cao", "review tot", "uy tin", "top rated", "high rating")):
            chips.append(ChipType.TOP_RATED)
        if any(k in norm for k in ("ban chay", "nhieu nguoi mua", "hot", "best selling", "bestseller")):
            chips.append(ChipType.BEST_SELLING)

        # Source include / exclude
        include_sources: list[ProductSource] = [ProductSource(s) for s in base.get("include_sources", [])]
        exclude_sources: list[ProductSource] = [ProductSource(s) for s in base.get("exclude_sources", [])]
        requested_sources: list[ProductSource] = []
        for src, kws in SOURCE_KEYWORDS.items():
            for kw in kws:
                if f"khong lay {kw}" in norm or f"tru {kw}" in norm or f"no {kw}" in norm:
                    if src not in exclude_sources:
                        exclude_sources.append(src)
                elif re.search(rf"\b(?:chi|only)(?: (?:xem|lay|tu|show|on|from))? {re.escape(kw)}\b", norm):
                    if src not in requested_sources:
                        requested_sources.append(src)
        if requested_sources:
            include_sources = requested_sources
            exclude_sources = [src for src in exclude_sources if src not in requested_sources]

        # Occasion
        occasion = base.get("occasion")
        if any(k in norm for k in ("dam cuoi", "di tiec", "party", "wedding")):
            occasion = "party"
        elif any(k in norm for k in ("cong so", "di lam", "office", "work")):
            occasion = "office"
        elif any(k in norm for k in ("di hoc", "school")):
            occasion = "school"
        elif any(k in norm for k in ("di bien", "beach")):
            occasion = "beach"
        elif any(k in norm for k in ("da lat", "thu dong", "lanh")):
            occasion = "cold_weather"
        elif any(k in norm for k in ("di choi", "streetwear", "casual", "hen ho")):
            occasion = "casual"

        # Keywords extraction (preserve core product nouns)
        stopwords = {
            "tim",
            "giup",
            "minh",
            "muon",
            "mua",
            "mot",
            "bo",
            "do",
            "mac",
            "di",
            "duoi",
            "tren",
            "den",
            "toi",
            "thoi",
            "nhat",
            "chi",
            "khong",
            "lay",
            "danh",
            "gia",
            "cao",
            "ban",
            "chay",
            "re",
            "tot",
            "review",
            "uy",
            "tin",
            "nhieu",
            "nguoi",
            "cap",
            "hang",
            "chinh",
            "under",
            "top",
            "rated",
            "best",
            "selling",
        }
        raw_tokens = [t for t in re.split(r"[\s,./!?]+", message.strip()) if t]
        keywords_vi: list[str] = list(base.get("keywords_vi", [])) if is_refinement else []
        if not is_refinement:
            cleaned = [
                t
                for t in raw_tokens
                if normalize_vi(t) not in stopwords and not re.match(r"^\d+(?:k|tr)?$", normalize_vi(t))
            ]
            if cleaned:
                keywords_vi.append(" ".join(cleaned[:5]))
            for tok in cleaned:
                if len(tok) >= 3 and tok not in keywords_vi:
                    keywords_vi.append(tok)

        keywords_en: list[str] = list(base.get("keywords_en", [])) if is_refinement else []
        en_hints = {
            "bomber": "bomber jacket",
            "hoodie": "hoodie",
            "blazer": "blazer",
            "cardigan": "cardigan",
            "sneaker": "sneaker",
            "loafer": "loafer",
            "boots": "boots",
            "tote": "tote bag",
            "polo": "polo shirt",
            "linen": "linen shirt",
            "jean": "jeans",
            "cargo": "cargo pants",
            "denim": "denim jacket",
        }
        for k, en_val in en_hints.items():
            if k in norm and en_val not in keywords_en:
                keywords_en.append(en_val)

        # Ask at most once. A reply can leave some filters open.
        needs_clarification = False
        clarify: ClarifyQuestion | None = None
        has_specific_item = any(
            k in norm
            for k in (
                "bomber",
                "thun",
                "jean",
                "midi",
                "sneaker",
                "so mi",
                "quan tay",
                "hoodie",
                "tote",
                "polo",
                "chan vay",
                "blazer",
                "cargo",
                "loafer",
                "cardigan",
                "kinh",
                "denim",
                "short",
                "tui deo",
                "boots",
                "that lung",
                "linen",
                "balo",
                "mu luoi trai",
            )
        )
        if (
            not is_refinement
            and not gender
            and price_max is None
            and ((not has_specific_item and not brand) or occasion in ("party", "cold_weather"))
        ):
            needs_clarification = True
            if locale == "en":
                clarify = ClarifyQuestion(
                    question="Who are you shopping for and what is your budget range?",
                    reason="missing_gender_and_budget",
                    quick_replies=["Men · under 500k", "Women · under 500k", "Men · 500k–1M", "Women · 500k–1M"],
                )
            else:
                clarify = ClarifyQuestion(
                    question="Bạn tìm đồ cho nam hay nữ và ngân sách khoảng bao nhiêu ạ?",
                    reason="missing_gender_and_budget",
                    quick_replies=["Nam · dưới 500k", "Nữ · dưới 500k", "Nam · 500k–1 triệu", "Nữ · 500k–1 triệu"],
                )
        elif not is_refinement and not gender and category in GENDERED_CATEGORIES and not brand:
            needs_clarification = True
            clarify = ClarifyQuestion(
                question="Are you looking for men's, women's, or unisex items?"
                if locale == "en"
                else "Bạn muốn xem đồ nam, nữ hay unisex?",
                reason="missing_gender",
                quick_replies=["Men", "Women", "Unisex"] if locale == "en" else ["Nam", "Nữ", "Unisex"],
            )

        assumptions: list[str] = []
        if not needs_clarification and not gender:
            assumptions.append("Hiển thị cả mẫu nam/nữ/unisex phù hợp nhất")

        return ParsedIntent(
            raw_query=message,
            locale=locale,
            category=category,
            keywords_vi=keywords_vi,
            keywords_en=keywords_en,
            brand=brand,
            gender=gender,
            color=color,
            material=material,
            occasion=occasion,
            price_min=price_min,
            price_max=price_max,
            chips=chips,
            include_sources=include_sources,
            exclude_sources=exclude_sources,
            is_refinement=is_refinement,
            assumptions=assumptions,
            needs_clarification=needs_clarification,
            clarify=clarify,
        )
