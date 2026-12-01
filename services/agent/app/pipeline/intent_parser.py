from __future__ import annotations

import re
from typing import Any

from app.connectors.normalizers import has_shorts_phrase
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
   - top_rated: 'đánh giá cao', 'review tốt', 'uy tín', 'top rated', 'well reviewed', 'well rated', 'highly rated', 'good reviews'
   - best_selling: 'bán chạy', 'nhiều người mua', 'hot', 'best selling'
5. Set needs_clarification=true ONLY when critical info (gender AND budget) is missing on a broad/vague request like 'đồ đi đám cưới' or 'áo khoác đi Đà Lạt'. Ask at most 1 concise question with 3-4 quick_replies.
6. Treat a clarification reply ('Men · under 500k', 'Nữ') as updates to the previous search. Keep its product category and keywords unless the user names a new product.
"""

CATEGORY_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    (
        "outerwear",
        (
            "bomber",
            "ao khoac",
            "khoac",
            "jacket",
            "hoodie",
            "blazer",
            "cardigan",
            "coat",
            "mang to",
            "gile",
            "vest",
            "windbreaker",
            "varsity",
        ),
    ),
    (
        "bottoms",
        (
            "chan vay",
            "skirt",
            "quan jean",
            "quan tay",
            "quan au",
            "quan cargo",
            "quan short",
            "quan dui",
            "quan ngan",
            "shorts",
            "jorts",
            "quan kaki",
            "quan dai",
            "quan ong",
            "quan",
            "jeans",
            "jean",
            "trouser",
            "pants",
            "culottes",
        ),
    ),
    ("dresses", ("vay", "dam", "dress", "dresses", "maxi", "midi")),
    ("shoes", ("giay", "sneaker", "loafer", "boots", "boot", "sandal", "dep", "shoe", "oxford", "derby")),
    (
        "bags",
        ("tui xach", "tui deo", "tui", "tote", "balo", "backpack", "crossbody", "bag", "vi da", "wallet", "clutch"),
    ),
    (
        "accessories",
        (
            "kinh mat",
            "kinh",
            "mu luoi trai",
            "mu",
            "non",
            "that lung",
            "day lung",
            "belt",
            "sunglass",
            "cap",
            "hat",
            "tat",
            "vo",
            "socks",
        ),
    ),
    (
        "tops",
        (
            "ao thun",
            "ao so mi",
            "so mi",
            "ao polo",
            "polo",
            "ao phong",
            "ao len",
            "ao ni",
            "sweater",
            "sweatshirt",
            "croptop",
            "crop top",
            "tanktop",
            "tank top",
            "blouse",
            "t-shirt",
            "tshirt",
            "shirt",
            "tee",
            "top",
            "ao",
        ),
    ),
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
    ("red", ("mau do", "do", "red")),
    ("pink", ("mau hong", "hong", "pink")),
]

MATERIAL_MAP: list[tuple[str, tuple[str, ...]]] = [
    ("cotton", ("cotton",)),
    ("linen", ("linen", "vai dui")),
    ("denim", ("denim", "quan bo")),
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
_SOURCE_BY_NAME = {name: source for source, names in SOURCE_KEYWORDS.items() for name in names}
_SOURCE_NAME = "|".join(re.escape(name) for name in sorted(_SOURCE_BY_NAME, key=len, reverse=True))
_EXCLUDE_SOURCE_PREFIX = r"khong (?:lay|tim)(?: (?:tren|o))?|tru|without|exclude|no"
_INCLUDE_SOURCE_PREFIX = r"chi(?: tim)?(?: (?:tren|o))?|tren|o|on|from|only"
_SOURCE_SEPARATOR = r",(?:\s*(?:va|hoac|and|or)\b)?|/|\b(?:va|hoac|and|or)\b"
_SOURCE_CLAUSE = re.compile(
    rf"\b(?P<prefix>{_EXCLUDE_SOURCE_PREFIX}|{_INCLUDE_SOURCE_PREFIX})\s+"
    rf"(?P<names>(?:{_SOURCE_NAME})"
    rf"(?:\s*(?:{_SOURCE_SEPARATOR})\s*(?:(?:tren|o|on|from)\s+)?(?:{_SOURCE_NAME}))*)\b"
)
_SOURCE_TOKEN = re.compile(rf"\b(?:{_SOURCE_NAME})\b")

REFINEMENT_HINTS = ("re hon", "cheaper", "mau ", "thoi", "doi sang", "duoi ", "chi ", "khong lay", "them ")
MONEY_PATTERN = (
    r"(\d{1,3}(?:[., ]\d{3})+(?=\s*(?:dong|vnd|d)\b)|\d+(?:[.,]\d+)?)"
    r"\s*(million|trieu|nghin|ngan|dong|vnd|tr|k|m|d)\b"
)
GENDER_REPLY = r"\b(nam|nu|men|women|male|female|unisex)\b"


def _extract_sources(text: str) -> tuple[list[ProductSource], list[ProductSource]]:
    included: list[ProductSource] = []
    excluded: list[ProductSource] = []
    for clause in _SOURCE_CLAUSE.finditer(text):
        target = excluded if re.fullmatch(_EXCLUDE_SOURCE_PREFIX, clause["prefix"]) else included
        target.extend(_SOURCE_BY_NAME[name] for name in _SOURCE_TOKEN.findall(clause["names"]))
    return list(dict.fromkeys(included)), list(dict.fromkeys(excluded))


def _parse_money_token(num_str: str, unit: str) -> int:
    u = unit.lower().strip()
    if u in ("dong", "vnd", "d") and re.fullmatch(r"\d{1,3}(?:[., ]\d{3})+", num_str):
        return int(re.sub(r"\D", "", num_str))
    val = float(num_str.replace(" ", "").replace(",", "."))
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
        rf"(?:\b(?:duoi|under|below|up to|toi da|ngan sach|max|tam|khoang)\b|<=?|≤)\s*{MONEY_PATTERN}",
        norm_text,
    )
    # Min price: "tren 500k", "over 500k"
    min_match = re.search(rf"(?:\b(?:tren|over|tu)\b|>=?|≥)\s*{MONEY_PATTERN}", norm_text)
    return (
        _parse_money_token(min_match.group(1), min_match.group(2)) if min_match else None,
        _parse_money_token(max_match.group(1), max_match.group(2)) if max_match else None,
    )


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

        # A short clarification reply has a known scope and only updates its stated filters.
        answering_clarification = bool(
            previous_intent and previous_intent.get("needs_clarification") and rule_intent.is_refinement
        )
        requested_sources, excluded_sources = _extract_sources(normalize_vi(message))
        has_source_instruction = bool(requested_sources or excluded_sources)
        intent = llm_intent or rule_intent
        if answering_clarification or (has_source_instruction and rule_intent.is_refinement):
            intent = rule_intent
        elif llm_intent is not None:
            intent.raw_query = message
            intent.category = rule_intent.category or intent.category
            # Never let the LLM block a clear direct product search (including short queries like 'áo khoác', 'giày', 'bomber')
            if rule_intent.category and not rule_intent.needs_clarification:
                intent.needs_clarification = False
                intent.clarify = None
            # Ensure deterministic hard filters (prices, explicit source exclusions) aren't lost
            if rule_intent.price_max is not None:
                intent.price_max = rule_intent.price_max
            if rule_intent.price_min is not None:
                intent.price_min = rule_intent.price_min
            if rule_intent.chips:
                merged_chips = list(dict.fromkeys([*intent.chips, *rule_intent.chips]))
                intent = intent.model_copy(update={"chips": merged_chips})
                intent = ParsedIntent.model_validate(intent.model_dump())
            if has_source_instruction or (not intent.exclude_sources and rule_intent.exclude_sources):
                intent.exclude_sources = rule_intent.exclude_sources
            if has_source_instruction or (not intent.include_sources and rule_intent.include_sources):
                intent.include_sources = rule_intent.include_sources
            if has_shorts_phrase(message):
                intent.keywords_vi = list(dict.fromkeys([*rule_intent.keywords_vi, *intent.keywords_vi]))
                intent.material = rule_intent.material
            elif not intent.keywords_vi:
                intent.keywords_vi = rule_intent.keywords_vi

        # 3. Apply UI filters without widening a price bound written in the current message.
        if ui_chips:
            intent.chips = list(intent.chips) + list(ui_chips)
            intent = intent.model_copy(update={"chips": intent.chips})
            intent = ParsedIntent.model_validate(intent.model_dump())
        if ui_price_min is not None or ui_price_max is not None:
            explicit_min, explicit_max = _extract_prices(normalize_vi(message))
            if ui_price_min is not None:
                intent.price_min = max(ui_price_min, explicit_min) if explicit_min is not None else ui_price_min
            if ui_price_max is not None:
                intent.price_max = min(ui_price_max, explicit_max) if explicit_max is not None else ui_price_max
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
        norm_raw = normalize_vi(message)
        norm_clean = re.sub(r"['’]s\b", "", norm_raw)
        norm_clean = re.sub(r"[^\w\s-]+", " ", norm_clean)
        norm_clean = re.sub(r"\s+", " ", norm_clean).strip()
        norm = f" {norm_clean} "
        detected_locale = (
            "en"
            if (
                locale == "en"
                or any(
                    w in norm
                    for w in (
                        " under ",
                        " men ",
                        " women ",
                        " jacket ",
                        " sneaker ",
                        " jeans ",
                        " dress ",
                        " shoes ",
                        " shirt ",
                    )
                )
            )
            else "vi"
        )

        # "Đám cưới" is an occasion. It must not be classified as "đầm".
        product_text = norm.replace(" dam cuoi ", " ")
        category = next(
            (
                cat
                for cat, patterns in CATEGORY_PATTERNS
                if any(re.search(rf"\b{re.escape(p)}s?\b", product_text) for p in patterns)
            ),
            None,
        )
        price_min, price_max = _extract_prices(norm)
        requested_sources, omitted_sources = _extract_sources(norm_raw)
        clarification_reply = (
            previous_intent
            and previous_intent.get("needs_clarification")
            and (re.search(GENDER_REPLY, norm) or price_min is not None or price_max is not None)
        )
        base: dict[str, Any] = {}
        is_refinement = False
        if (
            previous_intent
            and category is None
            and (
                ((requested_sources or omitted_sources) and len(message.split()) <= 12)
                or (len(message.split()) <= 6 and (clarification_reply or any(h in norm for h in REFINEMENT_HINTS)))
            )
        ):
            base = dict(previous_intent)
            is_refinement = True

        category = category or base.get("category")

        # Gender
        gender = base.get("gender")
        if any(w in norm for w in (" unisex ",)):
            gender = "unisex"
        elif any(w in norm for w in (" nam ", " men ", " male ", " ban nam ")):
            gender = "male"
        elif any(w in norm for w in (" nu ", " women ", " female ", " ban nu ")):
            gender = "female"
        elif not gender and profile and profile.gender:
            gender = profile.gender

        # Color
        color = base.get("color")
        for canonical_color, patterns in COLOR_MAP:
            if any(re.search(rf"\b{re.escape(p.strip())}\b", norm) for p in patterns):
                color = canonical_color
                break

        # Material
        material = base.get("material")
        material_text = normalize_vi(re.sub(r"\bđũi\b", "linen", message, flags=re.IGNORECASE))
        for mat, patterns in MATERIAL_MAP:
            if any(re.search(rf"\b{re.escape(p.strip())}\b", material_text) for p in patterns):
                material = mat
                break

        # Brand
        brand = base.get("brand")
        for b in BRANDS:
            if normalize_vi(b) in norm:
                brand = b
                break

        # Prices
        if price_min is None and price_max is None:
            price_min, price_max = base.get("price_min"), base.get("price_max")
        if is_refinement and any(k in norm for k in ("re hon", "cheaper")) and price_max:
            price_max = int(round(price_max * 0.85))

        # Chips
        chips: list[ChipType] = [ChipType(c) for c in base.get("chips", [])]
        if any(k in norm for k in ("re thoi", "tiet kiem", "gia re", "re hon", "cheapest", "cheap")):
            chips.append(ChipType.CHEAPEST)
        if any(k in norm for k in ("cao cap", "xin", "hang hieu", "chinh hang", "premium", "luxury")):
            chips.append(ChipType.PREMIUM)
        top_rated_text = norm.replace("-", " ")
        if any(
            k in top_rated_text
            for k in (
                "danh gia cao",
                "review tot",
                "uy tin",
                "top rated",
                "high rating",
                "well reviewed",
                "well rated",
                "highly rated",
                "good reviews",
                "good review",
            )
        ):
            chips.append(ChipType.TOP_RATED)
        if any(k in norm for k in ("ban chay", "nhieu nguoi mua", "hot", "best selling", "bestseller")):
            chips.append(ChipType.BEST_SELLING)

        # Source include / exclude
        include_sources = requested_sources or [ProductSource(s) for s in base.get("include_sources", [])]
        exclude_sources = [ProductSource(s) for s in base.get("exclude_sources", []) if s not in requested_sources]
        exclude_sources = list(dict.fromkeys([*exclude_sources, *omitted_sources]))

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

        # Keywords extraction (preserve core product nouns, strip gender/color/fit/conversational filler)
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
            "va",
            "hoac",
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
            "over",
            "shopee",
            "lazada",
            "tiktok",
            "tiki",
            "shop",
            "below",
            "million",
            "trieu",
            "nghin",
            "ngan",
            "dong",
            "vnd",
            "top",
            "rated",
            "best",
            "selling",
            "well",
            "reviewed",
            "reviews",
            "good",
            "highly",
            "for",
            "with",
            "and",
            "the",
            "men",
            "women",
            "male",
            "female",
            "unisex",
            "nam",
            "nu",
            "mau",
            "black",
            "white",
            "red",
            "blue",
            "navy",
            "grey",
            "gray",
            "beige",
            "cream",
            "brown",
            "olive",
            "green",
            "pink",
            "trang",
            "xam",
            "ghi",
            "be",
            "kem",
            "nau",
            "reu",
            "hong",
            "vang",
            "straight",
            "slim",
            "regular",
            "oversize",
            "oversized",
            "relaxed",
            "nao",
            "ok",
            "okay",
            "gi",
            "sao",
            "vay",
            "nhi",
            "nha",
            "nhe",
            "roi",
            "duoc",
            "chon",
            "dep",
            "hon",
            "cai",
            "co",
            "which",
            "one",
            "hello",
            "hi",
            "hey",
            "thanks",
        }
        raw_tokens = [t for t in re.split(r"[\s,./!?-]+", re.sub(r"['’]s\b", "", message.strip())) if t]
        keywords_vi: list[str] = list(base.get("keywords_vi", [])) if is_refinement else []
        if not is_refinement:
            cleaned = [
                t
                for t in raw_tokens
                if normalize_vi(t).strip("'’-") not in stopwords
                and not re.fullmatch(r"\d+(?:[.,]\d+)?(?:k|m|tr|trieu|million)?", normalize_vi(t))
            ]
            if has_shorts_phrase(message):
                keywords_vi.extend(("quần short", "quần đùi", "quần ngắn"))
            if cleaned:
                phrase = " ".join(cleaned[:5])
                if phrase not in keywords_vi:
                    keywords_vi.append(phrase)
            for tok in cleaned:
                if len(tok) >= 3 and tok not in keywords_vi:
                    keywords_vi.append(tok)
            if (
                detected_locale == "en"
                and any(w in norm for w in (" jean ", " jeans "))
                and "quan jean" not in keywords_vi
            ):
                keywords_vi.append("quan jean")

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

        # Clarification gate (Overview §3.1): only ask 1 question when the query is genuinely broad/vague
        # (no product category & no brand, OR a broad occasion like 'đồ đi đám cưới' / 'áo khoác đi Đà Lạt').
        # Direct short product queries like 'áo khoác', 'giày', 'váy', 'túi', 'quần', 'sweater' search immediately.
        needs_clarification = False
        clarify: ClarifyQuestion | None = None
        if (
            not is_refinement
            and not gender
            and price_max is None
            and ((category is None and not brand) or occasion in ("party", "cold_weather"))
        ):
            needs_clarification = True
            if detected_locale == "en":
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

        assumptions: list[str] = []
        if not needs_clarification and not gender:
            assumptions.append("Hiển thị cả mẫu nam/nữ/unisex phù hợp nhất")

        return ParsedIntent(
            raw_query=message,
            locale=detected_locale,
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
