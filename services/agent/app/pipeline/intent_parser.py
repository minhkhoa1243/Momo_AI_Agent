from __future__ import annotations

import asyncio
import difflib
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.connectors.normalizers import has_shorts_phrase, infer_color, normalize_color, remove_dress_homographs
from app.connectors.search_query import strip_marketplace_terms
from app.connectors.shopify_haravan import DEFAULT_VN_LOCAL_BRANDS
from app.providers.database import normalize_vi
from app.providers.llm import LLMProvider, TokenUsage
from app.schemas.chat import UserProfileContext
from app.schemas.intent import ChipType, ClarifyQuestion, ParsedIntent
from app.schemas.product import ProductSource
from app.search_constraints import brand_key, mentions_brand, price_bounds, without_vnd_amounts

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
5. A named item, brand or model such as 'sneaker', 'giày Nike' or 'váy midi' can be searched without gender or budget. Ask at most 1 question on a broad styling request such as 'đồ đi đám cưới' when both filters are missing.
6. Treat a clarification reply ('Men · under 500k', 'Nữ') as updates to the previous search. Keep its product category and keywords unless the user names a new product.
7. Set is_conversational=true (with category=null and needs_clarification=false) when the user sends greetings, short acknowledgements ('ok', 'ok k', 'thanks', 'haha'), profanity/venting ('má mày', 'wtf'), or general chat that is NOT asking to search or filter fashion products. Write a brief, natural, polite conversational_reply in the user's language (Vietnamese if they write Vietnamese, otherwise English).
8. An isolated brand name is a brand search. Keep the brand name in brand and keywords; only set category when the user names a product type.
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
    ("shoes", ("giay", "sneaker", "trainer", "loafer", "boot", "sandal", "dep", "shoe", "heel", "oxford", "derby")),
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
    "FNOS",
    "RVB",
    "Coolmate",
    "Levents",
    "DirtyCoins",
    "Degrey",
    "Swe",
    "Routine",
    "Uniqlo",
    "Nike",
    "Adidas",
    "New Balance",
    "Puma",
    "Converse",
    "Vans",
    "Skechers",
    "Asics",
    "Ananas",
    "Biti's",
    "Pedro",
    "Zara",
    "MLB",
    "Converse",
    "New Balance",
    "H&M",
    "Owen",
    "Yody",
    "4MEN",
    "Elpis",
    "IVY moda",
    "Vans",
    "Puma",
    "Charles & Keith",
    "Lacoste",
    "Levi's",
    "Marc",
)
_BRAND_ALIASES = {"ranverbae": "RVB", "rvb official": "RVB", "fnos official": "FNOS"}

_TYPO_VOCAB = (
    "bomber",
    "hoodie",
    "blazer",
    "cardigan",
    "sweater",
    "sweatshirt",
    "croptop",
    "jacket",
    "sneaker",
    "sneakers",
    "loafer",
    "sandal",
    "boots",
    "jeans",
    "trouser",
    "backpack",
    "sunglasses",
)

_NEGATED_COLOR_RE = re.compile(
    r"\b(?:khong phai|khong lay|khong thich|tru|bo|not|no|except|without)\s+(?:mau\s+)?"
    r"(xanh reu|xanh navy|xanh than|xanh duong|xanh la|xanh|reu|navy|beige|cream|kem|be|den|trang|xam|ghi|nau|do|hong|vang|cam|tim|black|white|grey|gray|brown|blue|red|pink|olive|green|yellow|orange|purple)\b"
)

SOURCE_KEYWORDS: dict[ProductSource, tuple[str, ...]] = {
    ProductSource.SHOPEE: ("shopee",),
    ProductSource.LAZADA: ("lazada", "lzd"),
    ProductSource.TIKI: ("tiki",),
    ProductSource.TIKTOK_SHOP: ("tiktok shop", "tiktokshop", "tik tok shop", "tik tok", "tiktok", "tts"),
    ProductSource.LOCAL_BRAND: ("local brand", "local brands", "localbrand", "localbrands"),
}
_SOURCE_BY_NAME = {name: source for source, names in SOURCE_KEYWORDS.items() for name in names}
_SOURCE_NAME = "|".join(re.escape(name) for name in sorted(_SOURCE_BY_NAME, key=len, reverse=True))
_EXCLUDE_SOURCE_PREFIX = r"khong(?: (?:lay|tim|mua))?(?: (?:tren|o))?|tru|bo qua|without|exclude|no"
_INCLUDE_SOURCE_PREFIX = r"chi(?: tim)?(?: (?:tren|o))?|tren|o|on|from|only"
_SOURCE_SEPARATOR = r",(?:\s*(?:va|hoac|and|or)\b)?|/|\b(?:va|hoac|and|or)\b"
_SOURCE_CLAUSE = re.compile(
    rf"\b(?P<prefix>{_EXCLUDE_SOURCE_PREFIX}|{_INCLUDE_SOURCE_PREFIX})\s+"
    rf"(?P<names>(?:{_SOURCE_NAME})"
    rf"(?:\s*(?:{_SOURCE_SEPARATOR})\s*(?:(?:tren|o|on|from)\s+)?(?:{_SOURCE_NAME}))*)\b"
)
_SOURCE_TOKEN = re.compile(rf"\b(?:{_SOURCE_NAME})\b")

REFINEMENT_HINTS = ("re hon", "cheaper", "mau ", "thoi", "doi sang", "duoi ", "chi ", "khong lay", "them ")
_VI_DIACRITIC_RE = re.compile(r"[àáảãạăắằẳẵặâấầẩẫậđèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵ]", re.IGNORECASE)
_VI_CASUAL_HINTS = (
    " ok k ",
    " cam on ",
    " xin chao ",
    " chao ",
    " ma may ",
    " me may ",
    " khong ",
    " khum ",
    " ban oi ",
    " oi ",
    " vcl ",
    " dm ",
    " deo ",
)
_CONVERSATIONAL_EXACT = frozenset(
    {
        "ok",
        "ok k",
        "ok ko",
        "ok khong",
        "oke",
        "okay",
        "k",
        "kk",
        "uk",
        "uh",
        "uhm",
        "um",
        "yes",
        "no",
        "yep",
        "nope",
        "hi",
        "hello",
        "hey",
        "yo",
        "alo",
        "chao",
        "xin chao",
        "thanks",
        "thank you",
        "ty",
        "tks",
        "cam on",
        "haha",
        "hihi",
        "hehe",
        "lol",
        "lmao",
        "test",
        "testing",
        "ping",
        "e",
        "oi",
        "a",
        "h",
        "hmm",
    }
)
_PROFANITY_OR_VENTING = (
    " ma may ",
    " me may ",
    " dit ",
    " dm ",
    " dmm ",
    " vcl ",
    " vl ",
    " cc ",
    " cl ",
    " deo ",
    " ngu ",
    " fuck ",
    " shit ",
    " wtf ",
    " bitch ",
    " damn ",
)
_SHOPPING_ACTION_HINTS = (
    " tim ",
    " mua ",
    " mac ",
    " do ",
    " outfit ",
    " phoi ",
    " set ",
    " combo ",
    " style ",
    " shop ",
    " recommend ",
    " find ",
    " buy ",
    " wear ",
    " look for ",
    " search ",
)
_SHORTHAND_MONEY = re.compile(r"\b(\d+)\s*(tr|trieu|m)\s*(\d{1,2})\b")
GENDER_REPLY = r"\b(nam|nu|men|women|male|female|unisex)\b"
BRAND_PREFIX = re.compile(r"^(?:local brand|brand|thuong hieu)\s+", re.I)


# English filler words in the keyword stopword list. They only apply to unaccented tokens, so accented
# Vietnamese words that fold to the same ASCII (e.g. "ồn" -> "on") stay in the search keywords.
_EN_FILLER_STOPWORDS = frozenset(
    {
        "for",
        "with",
        "and",
        "the",
        "to",
        "a",
        "an",
        "of",
        "in",
        "on",
        "at",
        "or",
        "by",
        "from",
        "about",
        "my",
        "your",
        "our",
        "their",
        "me",
        "i",
        "you",
        "it",
        "this",
        "that",
        "is",
        "are",
        "one",
        "hi",
    }
)


def _brand_candidate(message: str) -> tuple[str | None, bool]:
    """Extract short standalone brand queries without assuming every word is a brand."""
    cleaned = message.strip()
    prefix = BRAND_PREFIX.match(normalize_vi(cleaned))
    if prefix:
        # The recognized prefix consists of the same number of words after accent folding.
        cleaned = " ".join(cleaned.split()[len(prefix[0].split()) :])
    if re.fullmatch(r"[^\W\d][\w .&+'’\-]{1,62}", cleaned) and 1 <= len(cleaned.split()) <= 4:
        return cleaned, bool(prefix)
    return None, False


_NON_BRAND_TERMS = {
    "nam",
    "nu",
    "men",
    "women",
    "male",
    "female",
    "unisex",
    "tre em",
    "do",
    "quan ao",
    "thoi trang",
    "fashion",
    "clothes",
    "hang moi",
    "shopee",
    "tiki",
    "lazada",
    "lzd",
    "tiktok",
    "tiktok shop",
    "tiktokshop",
    "tik tok",
    "tik tok shop",
    "tts",
    "local brand",
    "local brands",
    "localbrand",
    "localbrands",
    "tim kiem",
    "search",
    "review",
    "reviews",
    "price",
    "gia",
    "xin chao",
}

_ITEM_BRAND = re.compile(
    r"\b(?:quần\s+(?:đùi|ngắn|shorts?|dài|jeans?|tây|âu)|áo\s+(?:thun|polo|khoác|sơ\s+mi)|"
    r"giày\s+(?:lười|thể\s+thao|sneakers?|boots?)|váy|đầm|shorts?|sneakers?|loafers?|boots?|t-shirts?|jackets?|"
    r"áo|quần|giày|túi|hoodies?|blazers?|skirts?|dresses)\b",
    re.I,
)


def _brand_from_item_query(message: str) -> str | None:
    item = _ITEM_BRAND.search(message)
    if not item:
        return None
    tail = re.split(
        r"(?:^|\s+)(?:dưới|duoi|trên|tren|under|over|tối đa|từ|from|tại|ở|on|nam|nữ|men|women|budget|"
        r"shopee|lazada|lzd|tiki|tik\s*tok\s*shop|tiktokshop|tiktok|tik\s*tok|local\s*brands?|localbrand|localbrands|"
        r"không\s+lấy|khong\s+lay|trừ|tru)\b|\s*[<>≤≥]|"
        r"\s+(?=\d[\d.,]*(?:k|tr|m|₫|đ)\b|\d{3,}\b)",
        message[item.end() :].strip(),
        maxsplit=1,
        flags=re.I,
    )[0]
    explicit = re.match(r"(?:của|brand|thương hiệu)\s+", tail, re.I)
    if explicit:
        return _brand_candidate(tail[explicit.end() :])[0]
    norm_tail = normalize_vi(tail)
    # Treat residual descriptors as keywords, and keep plausible new names even when typed in lowercase.
    descriptors = r"\b(?:nam|nu|men|women|mau|dep|re|tot|gon|dai|ngan|ong|chat|cotton|linen|kaki|jeans?|"
    descriptors += r"the thao|cao cap|form|slim|oversize|size|de|ben|gia|budget|trang|den|do|xanh|kem|be|with|for|"
    descriptors += r"vai|chong|di|mac|kieu|dang|nhieu|mem|day|mong|nhe|thoang|hot|sang|cong so|basic)\b"
    garment_term = any(
        re.search(rf"\b{re.escape(term)}\b", norm_tail) for _, terms in CATEGORY_PATTERNS for term in terms
    )
    if tail and not garment_term and not re.search(descriptors, norm_tail) and not infer_color(tail):
        return _brand_candidate(tail)[0]
    head = message[: item.start()].strip()
    if head and head[0].isupper() and not any(hint in f" {normalize_vi(head)} " for hint in _SHOPPING_ACTION_HINTS):
        return _brand_candidate(head)[0]
    return None


def _normalize_money_shorthand(norm_text: str) -> str:
    """Convert Vietnamese shorthand like '1tr5' -> '1.5tr', '2tr25' -> '2.25tr', '1m5' -> '1.5m'."""
    return _SHORTHAND_MONEY.sub(lambda m: f"{m.group(1)}.{m.group(3)}{m.group(2)}", norm_text)


def _normalize_slang_and_typos(norm_clean: str) -> str:
    """Fix common space-dropped Vietnamese words and 1-2 char typos on fashion subtypes."""
    text = re.sub(r"\bsomi\b", "so mi", norm_clean)
    text = re.sub(r"\baothun\b", "ao thun", text)
    text = re.sub(r"\bquanjean\b", "quan jean", text)
    fixed: list[str] = []
    for tok in text.split():
        if len(tok) >= 4 and tok.isalpha() and tok not in _TYPO_VOCAB:
            matches = difflib.get_close_matches(tok, _TYPO_VOCAB, n=1, cutoff=0.78)
            fixed.append(matches[0] if matches else tok)
        else:
            fixed.append(tok)
    return " ".join(fixed)


def _extract_sources(text: str) -> tuple[list[ProductSource], list[ProductSource]]:
    included: list[ProductSource] = []
    excluded: list[ProductSource] = []
    spans: list[tuple[int, int]] = []
    for clause in _SOURCE_CLAUSE.finditer(text):
        spans.append(clause.span())
        target = excluded if re.fullmatch(_EXCLUDE_SOURCE_PREFIX, clause["prefix"].strip()) else included
        target.extend(_SOURCE_BY_NAME[name] for name in _SOURCE_TOKEN.findall(clause["names"]))
    remainder = text
    for start, end in reversed(spans):
        remainder = remainder[:start] + " " + remainder[end:]
    excluded_set = set(excluded)
    for name in _SOURCE_TOKEN.findall(remainder):
        src = _SOURCE_BY_NAME[name]
        if src not in excluded_set:
            included.append(src)
    return list(dict.fromkeys(included)), list(dict.fromkeys(excluded))


def apply_profile_defaults(intent: ParsedIntent, profile: UserProfileContext | None) -> ParsedIntent:
    if not profile or intent.is_conversational:
        return intent
    default_size = None
    if intent.category == "bottoms":
        default_size = profile.bottom_size or profile.size
    elif intent.category in {"tops", "outerwear", "dresses"}:
        default_size = profile.top_size or profile.size
    return intent.model_copy(
        update={
            "gender": intent.gender or profile.gender,
            "price_max": profile.default_budget
            if intent.price_min is None and intent.price_max is None
            else intent.price_max,
            "size": intent.size or default_size,
            "preferred_colors": [color for value in profile.liked_colors if (color := normalize_color(value))],
            "avoided_colors": [color for value in profile.avoided_colors if (color := normalize_color(value))],
            "preferred_sources": profile.preferred_sources,
            "preferred_styles": profile.styles,
        }
    )


class IntentParser:
    """B6: Parses VN/EN natural language shopping queries into ParsedIntent JSON."""

    def __init__(self, llm: LLMProvider, find_brand: Callable[[str], Awaitable[str | None]] | None = None):
        self._llm = llm
        self._find_brand = find_brand
        names = {*BRANDS, *(shop.brand_name for shop in DEFAULT_VN_LOCAL_BRANDS)}
        self._brands = sorted(names, key=lambda name: (-len(name), name))

    async def resolve_brand(self, message: str, intent: ParsedIntent) -> str | None:
        if intent.brand or intent.is_refinement:
            return intent.brand
        candidate, explicit = _brand_candidate(message)
        if intent.category:
            candidate = _brand_from_item_query(message)
            explicit = bool(candidate and re.search(r"\b(?:của|brand|thương hiệu)\b", message, re.I))
        if not candidate or (not explicit and intent.occasion):
            return None
        norm = normalize_vi(candidate)
        if not explicit and (
            norm in _CONVERSATIONAL_EXACT
            or norm in _NON_BRAND_TERMS
            or re.search(
                r"\b(?:cai|mau|mon)\s+nao\b|\b(?:nao\s+(?:ok|oke|okay|tot|on|dep|re|duoc)|which\s+one)\b",
                norm,
            )
            or any(p in f" {norm} " for p in _PROFANITY_OR_VENTING)
            or any(hint in f" {norm} " for hint in _SHOPPING_ACTION_HINTS)
        ):
            return None
        if self._find_brand:
            try:
                brand = await asyncio.wait_for(self._find_brand(candidate), timeout=1.0)
                if brand:
                    return brand
            except Exception:
                pass
        return candidate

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
        # Preserve exact names and filters supplied by the shopper.
        rule_intent = self.parse_deterministic(
            message=message,
            locale=locale,
            previous_intent=previous_intent,
            profile=profile,
        )

        candidate, explicit_brand = _brand_candidate(message)
        brand = await self.resolve_brand(message, rule_intent)
        if brand and not rule_intent.brand:
            rule_intent.brand = brand
            rule_intent.needs_clarification = False
            rule_intent.clarify = None
            rule_intent.is_conversational = False
            rule_intent.conversational_reply = None
            if explicit_brand or not rule_intent.keywords_vi:
                rule_intent.keywords_vi = [brand]

        # A short clarification reply has a known scope and only updates its stated filters.
        answering_clarification = bool(
            previous_intent and previous_intent.get("needs_clarification") and rule_intent.is_refinement
        )
        requested_sources, excluded_sources = _extract_sources(normalize_vi(message))
        has_source_instruction = bool(requested_sources or excluded_sources)
        llm_intent, usage = None, TokenUsage()
        if not (rule_intent.brand or answering_clarification or (has_source_instruction and rule_intent.is_refinement)):
            prompt = f"User message ({locale}): {message}\nPrevious intent: {previous_intent}\n"
            llm_intent, usage = await self._llm.generate_structured(
                prompt=prompt,
                response_model=ParsedIntent,
                system_instruction=INTENT_SYSTEM_PROMPT + (profile.prompt_context() if profile else ""),
                temperature=0.0,
            )
        intent = llm_intent or rule_intent
        if rule_intent.is_conversational:
            reply = llm_intent.conversational_reply if llm_intent and llm_intent.conversational_reply else None
            intent = rule_intent.model_copy(update={"conversational_reply": reply or rule_intent.conversational_reply})
        elif answering_clarification or (has_source_instruction and rule_intent.is_refinement):
            intent = rule_intent
        elif llm_intent is not None:
            intent.raw_query = message
            if llm_intent.is_conversational and not (
                rule_intent.category
                or rule_intent.brand
                or rule_intent.price_min is not None
                or rule_intent.price_max is not None
                or rule_intent.occasion
                or rule_intent.is_refinement
                or (candidate and len(candidate.split()) == 1 and rule_intent.keywords_vi)
            ):
                intent.locale = rule_intent.locale
                intent.category = None
                intent.needs_clarification = False
                intent.clarify = None
                return intent, usage
            intent.is_conversational = False
            intent.conversational_reply = None
            intent.category = rule_intent.category or intent.category
            has_concrete_item = (
                (rule_intent.category or rule_intent.brand) and not rule_intent.needs_clarification
            ) or (intent.category and rule_intent.keywords_vi and not rule_intent.occasion)
            if has_concrete_item:
                intent.needs_clarification = False
                intent.clarify = None
            # Ensure deterministic hard filters (prices, explicit source exclusions) aren't lost
            if rule_intent.price_max is not None:
                intent.price_max = rule_intent.price_max
            if rule_intent.price_min is not None:
                intent.price_min = rule_intent.price_min
            if not intent.occasion and rule_intent.occasion:
                intent.occasion = rule_intent.occasion
            if not intent.climate and rule_intent.climate:
                intent.climate = rule_intent.climate
            if not intent.style and rule_intent.style:
                intent.style = rule_intent.style
            if rule_intent.chips:
                merged_chips = list(dict.fromkeys([*intent.chips, *rule_intent.chips]))
                intent = intent.model_copy(update={"chips": merged_chips})
                intent = ParsedIntent.model_validate(intent.model_dump())
            if has_source_instruction or (not intent.exclude_sources and rule_intent.exclude_sources):
                intent.exclude_sources = rule_intent.exclude_sources
            if has_source_instruction or (not intent.include_sources and rule_intent.include_sources):
                intent.include_sources = rule_intent.include_sources
            if has_source_instruction:
                intent.keywords_vi = [cleaned for kw in intent.keywords_vi if (cleaned := strip_marketplace_terms(kw))]
                intent.keywords_en = [cleaned for kw in intent.keywords_en if (cleaned := strip_marketplace_terms(kw))]
            if has_shorts_phrase(message):
                intent.keywords_vi = list(dict.fromkeys([*rule_intent.keywords_vi, *intent.keywords_vi]))
                intent.material = rule_intent.material
            elif not intent.keywords_vi:
                intent.keywords_vi = rule_intent.keywords_vi

        if candidate and intent.brand and not intent.is_refinement and not intent.category:
            name = normalize_vi(intent.brand)
            entered = normalize_vi(_BRAND_ALIASES.get(normalize_vi(candidate), candidate))
            same_brand = brand_key(entered) == brand_key(name)
            if same_brand or (entered.startswith(name) and entered[len(name) :] in {" studio", " aesthetic club"}):
                intent.keywords_vi = [intent.brand]
                intent.keywords_en = []

        # A concrete brand or a short search term can be tried across the available sources immediately.
        if intent.brand or (
            candidate and len(candidate.split()) <= 2 and rule_intent.keywords_vi and not rule_intent.occasion
        ):
            intent.needs_clarification = False
            intent.clarify = None

        # 3. Apply UI filters without widening a price bound written in the current message.
        if ui_chips:
            intent.chips = list(intent.chips) + list(ui_chips)
            intent = intent.model_copy(update={"chips": intent.chips})
            intent = ParsedIntent.model_validate(intent.model_dump())
        if ui_price_min is not None or ui_price_max is not None:
            explicit_min, explicit_max = price_bounds(message)
            if ui_price_min is not None:
                intent.price_min = max(ui_price_min, explicit_min) if explicit_min is not None else ui_price_min
            if ui_price_max is not None:
                intent.price_max = min(ui_price_max, explicit_max) if explicit_max is not None else ui_price_max
        if ui_sources:
            intent.include_sources = list(ui_sources)

        return apply_profile_defaults(intent, profile), usage

    def parse_deterministic(
        self,
        message: str,
        locale: str = "vi",
        previous_intent: dict[str, Any] | None = None,
        profile: UserProfileContext | None = None,
    ) -> ParsedIntent:
        norm_raw = _normalize_money_shorthand(normalize_vi(message))
        norm_clean = re.sub(r"['’]s\b", "", norm_raw)
        norm_clean = re.sub(r"[^\w\s-]+", " ", norm_clean)
        norm_clean = re.sub(r"\s+", " ", norm_clean).strip()
        norm_clean = _normalize_slang_and_typos(norm_clean)
        norm = f" {norm_clean} "
        has_vi_signal = bool(_VI_DIACRITIC_RE.search(message)) or any(w in norm for w in _VI_CASUAL_HINTS)
        has_en_signal = any(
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
                " hello ",
                " thanks ",
                " thank you ",
            )
        )
        if has_vi_signal:
            detected_locale = "vi"
        elif has_en_signal or locale == "en":
            detected_locale = "en"
        else:
            detected_locale = "vi"

        # Keep the original accents long enough to distinguish đầm from đậm or đám.
        garment_text = remove_dress_homographs(message)
        category_text = normalize_vi(garment_text)
        category_text = re.sub(r"[^\w\s-]+", " ", category_text)
        category_text = _normalize_slang_and_typos(" ".join(category_text.split()))
        product_text = f" {category_text} ".replace(" dam cuoi ", " ")
        product_text = re.sub(r"\bdress (shoes?|shirts?)\b", r"\1", product_text)
        matched_categories = [
            cat
            for cat, patterns in CATEGORY_PATTERNS
            if any(re.search(rf"\b{re.escape(p)}s?\b", product_text) for p in patterns)
        ]
        # Multi-item combo queries (e.g. 'áo thun và quần jean') span 2+ categories -> don't force 1
        is_multi_item = len(matched_categories) >= 2 and bool(
            re.search(r"\b(?:va|and|voi|kem|set|combo|ca bo|nguyen bo)\b|\+", product_text)
        )
        category = None if is_multi_item else (matched_categories[0] if matched_categories else None)

        price_min, price_max = price_bounds(message)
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
            and not matched_categories
            and (
                ((requested_sources or omitted_sources) and len(message.split()) <= 12)
                or (len(message.split()) <= 6 and (clarification_reply or any(h in norm for h in REFINEMENT_HINTS)))
            )
        ):
            base = dict(previous_intent)
            is_refinement = True

        category = category or (None if is_multi_item else base.get("category"))

        # Gender
        gender = base.get("gender")
        if any(w in norm for w in (" unisex ",)):
            gender = "unisex"
        elif any(w in norm for w in (" nam ", " men ", " male ", " ban nam ")):
            gender = "male"
        elif any(w in norm for w in (" nu ", " women ", " female ", " ban nu ", " ban gai ")):
            gender = "female"
        elif not gender and profile and profile.gender:
            gender = profile.gender

        # Color + negated colors (accent-aware so 'đồ' != 'đỏ' and 'đến' != 'đen')
        exclude_colors: list[str] = list(base.get("exclude_colors", [])) if is_refinement else []
        for neg_match in _NEGATED_COLOR_RE.finditer(norm):
            neg_col = normalize_color(neg_match.group(1))
            if neg_col and neg_col not in exclude_colors:
                exclude_colors.append(neg_col)
        color_search_text = _NEGATED_COLOR_RE.sub(" ", norm)
        color = base.get("color")
        if not exclude_colors:
            detected_color = infer_color(message)
            if detected_color:
                color = "grey" if detected_color == "gray" else detected_color
            else:
                # Accentless fallback: only safe unambiguous tokens (never bare 'do'/'den' which collide with 'đồ'/'đến')
                for canonical_color, patterns in COLOR_MAP:
                    safe_patterns = [p for p in patterns if p not in ("do", "den")]
                    if any(re.search(rf"\b{re.escape(p.strip())}\b", color_search_text) for p in safe_patterns):
                        color = canonical_color
                        break
        if color and color in exclude_colors:
            color = None

        # Material
        material = base.get("material")
        material_text = normalize_vi(re.sub(r"\bđũi\b", "linen", message, flags=re.IGNORECASE))
        for mat, patterns in MATERIAL_MAP:
            if any(re.search(rf"\b{re.escape(p.strip())}\b", material_text) for p in patterns):
                material = mat
                break

        # Brand (strict word boundary so 'sweater' never matches 'Swe')
        brand = base.get("brand")
        for alias, canonical in _BRAND_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", norm_raw):
                brand = canonical
                break
        for b in self._brands:
            if mentions_brand(message, b):
                brand = b
                break

        brand_only = bool(brand and brand_key(message) == brand_key(brand))
        if brand_only:
            category = None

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
        if any(
            k in norm
            for k in (
                "ban chay",
                "nhieu nguoi mua",
                "nhieu nguoi mac",
                "nhieu nguoi dung",
                "pho bien",
                "ua chuong",
                "hot",
                "best selling",
                "bestseller",
            )
        ):
            chips.append(ChipType.BEST_SELLING)

        # Source include / exclude
        include_sources = requested_sources or [ProductSource(s) for s in base.get("include_sources", [])]
        exclude_sources = [ProductSource(s) for s in base.get("exclude_sources", []) if s not in requested_sources]
        exclude_sources = list(dict.fromkeys([*exclude_sources, *omitted_sources]))

        # Occasion & Weather/Climate context
        occasion = base.get("occasion")
        if any(k in norm for k in ("dam cuoi", "di tiec", "du tiec", "party", "wedding", "da hoi")):
            occasion = "party"
        elif any(k in norm for k in ("cong so", "di lam", "office", "work", "phong van")):
            occasion = "office"
        elif any(k in norm for k in ("hen ho", "di date", "date night")):
            occasion = "date"
        elif any(k in norm for k in ("the thao", "tap gym", "chay bo", "workout", "sport")):
            occasion = "sport"
        elif any(k in norm for k in ("di hoc", "school")):
            occasion = "school"
        elif any(k in norm for k in ("di bien", "beach")):
            occasion = "beach"
        elif any(k in norm for k in ("da lat", "thu dong", "lanh", "mua dong", "sapa")):
            occasion = "cold_weather"
        elif any(k in norm for k in ("di choi", "streetwear", "casual", "dao pho", "cafe")):
            occasion = "casual"

        climate = base.get("climate")
        if any(
            k in norm
            for k in (
                "troi nong",
                "mua he",
                "oi buc",
                "nang nong",
                "thoang mat",
                "sai gon",
                "di bien",
                "summer",
                "hot weather",
            )
        ):
            climate = "hot"
        elif any(
            k in norm
            for k in (
                "troi lanh",
                "mua dong",
                "thu dong",
                "da lat",
                "sapa",
                "giu nhiet",
                "winter",
                "cold weather",
                "lanh",
            )
        ):
            climate = "cold"
        elif any(k in norm for k in ("mua thu", "mat me", "se lanh", "autumn", "fall")):
            climate = "mild"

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
            "budget",
            "over",
            "shopee",
            "lazada",
            "lzd",
            "tiktok",
            "tiktokshop",
            "tik",
            "tok",
            "tts",
            "tiki",
            "shop",
            "localbrand",
            "localbrands",
            "tru",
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
            "to",
            "a",
            "an",
            "of",
            "in",
            "on",
            "at",
            "or",
            "by",
            "from",
            "about",
            "around",
            "my",
            "your",
            "our",
            "their",
            "me",
            "i",
            "you",
            "it",
            "this",
            "that",
            "these",
            "those",
            "is",
            "are",
            "want",
            "need",
            "find",
            "search",
            "buy",
            "get",
            "show",
            "looking",
            "please",
            "some",
            "match",
            "matching",
            "saved",
            "style",
            "styles",
            "styling",
            "outfit",
            "outfits",
            "make",
            "create",
            "build",
            "wear",
            "pair",
            "piece",
            "item",
            "items",
            "clothes",
            "clothing",
            "fashion",
            "something",
            "anything",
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
            "ngay",
            "cho",
            "em",
            "anh",
            "lam",
            "tao",
            "phoi",
            "mix",
            "len",
            "mon",
            "nay",
            "kia",
            "vai",
            "cua",
            "nua",
            "them",
            "xem",
            "voi",
            "choi",
            "which",
            "one",
            "hello",
            "hi",
            "hey",
            "thanks",
        }
        keyword_text = strip_marketplace_terms(without_vnd_amounts(garment_text))
        raw_tokens = [t for t in re.split(r"[\s,./!?&+()-]+", re.sub(r"['’]s\b", "", keyword_text.strip())) if t]
        keywords_vi: list[str] = list(base.get("keywords_vi", [])) if is_refinement else []
        if not is_refinement:
            cleaned = [
                t
                for t in raw_tokens
                if re.search(r"[a-z0-9]", normalize_vi(t))
                and (
                    normalize_vi(t).strip("'’-") not in stopwords
                    # English filler ("on", "in", "to", "an", "it", "my"...) must not swallow accented
                    # Vietnamese words that fold to the same ASCII: "ồn", "in", "tô", "ăn", "ít", "mỹ".
                    or (not t.isascii() and normalize_vi(t).strip("'’-") in _EN_FILLER_STOPWORDS)
                )
                and (t.lower() != "vay" or category in {"dresses", "bottoms"})
                and not re.fullmatch(r"\d+(?:[.,]\d+)?(?:k|m|tr|trieu|million)(?:\d{1,2})?|\d+", normalize_vi(t))
            ]
            if cleaned:
                keywords_vi.append(" ".join(cleaned[:5]))
            if has_shorts_phrase(message):
                keywords_vi.extend(
                    phrase for phrase in ("quần short", "quần đùi", "quần ngắn") if phrase not in keywords_vi
                )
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
            "the thao": "sneaker",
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

        if brand_only and brand:
            keywords_vi, keywords_en = [brand], []

        # Conversational / non-shopping gate: greetings, acknowledgements ('ok', 'ok k'),
        # profanity/venting ('má mày', 'wtf'), or 1-3 word filler with zero shopping signals.
        has_shopping_signal = bool(
            category
            or is_multi_item
            or brand
            or price_min is not None
            or price_max is not None
            or color
            or exclude_colors
            or material
            or occasion
            or chips
            or include_sources
            or exclude_sources
            or is_refinement
            or re.search(GENDER_REPLY, norm)
            or any(h in norm for h in _SHOPPING_ACTION_HINTS)
        )
        is_profanity = any(p in norm for p in _PROFANITY_OR_VENTING)
        is_exact_smalltalk = norm_clean in _CONVERSATIONAL_EXACT or norm_clean.startswith(
            ("cam on", "xin chao", "chao ban", "thank you", "thanks ")
        )
        is_conversational = False
        conversational_reply: str | None = None
        if not has_shopping_signal and (is_exact_smalltalk or is_profanity):
            is_conversational = True
            if is_profanity:
                conversational_reply = (
                    "Mình nghe đây, có vẻ kết quả vừa rồi chưa đúng ý bạn rồi. Bạn nhắn cụ thể món đồ, màu sắc hoặc tầm giá muốn tìm để mình lọc lại chuẩn hơn nhé!"
                    if detected_locale == "vi"
                    else "Sounds like the last results missed the mark. Tell me the exact item, style, or budget you want and I'll find much better options!"
                )
            elif norm_clean in {"ok", "ok k", "ok ko", "ok khong", "oke", "okay", "k", "kk", "uk", "uh", "yes"}:
                conversational_reply = (
                    "Ok bạn nha! Nếu cần tìm thêm món nào hoặc đổi màu, đổi tầm giá thì cứ nhắn mình nhé."
                    if detected_locale == "vi"
                    else "Got it! Let me know if you'd like to search for another item, adjust the budget, or filter by style."
                )
            elif norm_clean in {"thanks", "thank you", "ty", "tks", "cam on"}:
                conversational_reply = (
                    "Không có gì nè! Cần tìm thêm đồ hay phối outfit cứ nhắn mình nha."
                    if detected_locale == "vi"
                    else "You're welcome! Let me know anytime you want to browse more outfits or items."
                )
            else:
                conversational_reply = (
                    "Chào bạn! Mình là trợ lý tìm đồ thời trang ViseShoper. Bạn đang muốn tìm áo, quần, giày hay phối cả set trong tầm giá nào cứ nhắn mình nhé!"
                    if detected_locale == "vi"
                    else "Hi! I'm your ViseShoper fashion assistant. Tell me what item, style, or budget you're looking for and I'll find matching options!"
                )

        # Clarification gate (Overview §3.1): only ask 1 question when the query is genuinely broad/vague
        # (no product category & no brand, OR a broad occasion like 'đồ đi đám cưới' / 'áo khoác đi Đà Lạt').
        # Direct short product queries like 'áo khoác', 'giày', 'váy', 'túi', 'quần', 'sweater' search immediately.
        needs_clarification = False
        clarify: ClarifyQuestion | None = None
        has_specific_item = has_shorts_phrase(message) or any(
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
        needs_filters = (
            not is_conversational and not is_refinement and not gender and price_min is None and price_max is None
        )
        broad_occasion = (not category and not is_multi_item) or occasion in ("party", "cold_weather")
        if needs_filters and broad_occasion and not has_specific_item and not brand:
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
        if not is_conversational and not needs_clarification and not gender:
            assumptions.append("Hiển thị cả mẫu nam/nữ/unisex phù hợp nhất")

        return ParsedIntent(
            raw_query=message,
            locale=detected_locale,
            category=None if is_conversational else category,
            keywords_vi=[] if is_conversational else keywords_vi,
            keywords_en=[] if is_conversational else keywords_en,
            brand=None if is_conversational else brand,
            gender=None if is_conversational else gender,
            color=None if is_conversational else color,
            exclude_colors=[] if is_conversational else exclude_colors,
            material=None if is_conversational else material,
            occasion=None if is_conversational else occasion,
            climate=None if is_conversational else climate,
            price_min=None if is_conversational else price_min,
            price_max=None if is_conversational else price_max,
            chips=[] if is_conversational else chips,
            include_sources=[] if is_conversational else include_sources,
            exclude_sources=[] if is_conversational else exclude_sources,
            is_refinement=False if is_conversational else is_refinement,
            is_conversational=is_conversational,
            conversational_reply=conversational_reply,
            assumptions=assumptions,
            needs_clarification=needs_clarification,
            clarify=clarify,
        )
