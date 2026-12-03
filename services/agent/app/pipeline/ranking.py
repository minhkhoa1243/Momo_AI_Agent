from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit

from app.connectors.context_enrichment import check_context_compatibility, infer_subcategory
from app.connectors.gemini_db import is_unrequested_intimate_or_swim
from app.connectors.normalizers import (
    classify_fashion_title,
    has_shorts_phrase,
    infer_color,
    normalize_color,
    normalize_product_images,
)
from app.providers.database import normalize_vi
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import Product, ProductCard
from app.search_constraints import brand_evidence, brand_key, matches_garment_scope, words

# Overview §3.3 Bayesian rating prior
BAYESIAN_C = 20.0
BAYESIAN_M = 4.5
RELEVANCE_THRESHOLD = 0.35


def cover_product_sources(
    cards: list[ProductCard], limit: int, *, min_relative_relevance: float = 0.6
) -> list[ProductCard]:
    """Give each source with a relevant offer a chance in the first page.

    Only cards within `min_relative_relevance` of the best relevance score are promoted, so a weak
    match (a belt for a headphone query) is not pulled to the top just because its shop is new.
    """
    top = max((card.relevance_score for card in cards), default=0.0)
    floor = top * min_relative_relevance if top > 0 else 0.0
    seen = set()
    first, remaining = [], []
    for card in cards:
        sources = {card.source, *(offer.source for offer in card.other_offers or [])}
        if sources - seen and card.relevance_score >= floor:
            first.append(card)
            seen.update(sources)
        else:
            remaining.append(card)
    return [*first, *remaining][:limit]


def dedupe_ranked_cards(cards: list[ProductCard]) -> list[ProductCard]:
    """Keep the first ranked listing across tracked URLs or repeated shop offers."""
    links, offers = set(), set()
    unique = []
    for card in cards:
        try:
            parsed = urlsplit(card.url)
        except ValueError:
            unique.append(card)
            continue
        query = urlencode(
            sorted(
                (key, value)
                for key, value in parse_qsl(parsed.query)
                if not key.lower().startswith("utm_") and key.lower() not in {"spm", "fbclid", "gclid", "ref", "source"}
            )
        )
        host = (parsed.hostname or "").removeprefix("www.")
        link = (host, parsed.path.rstrip("/"), query)
        title = " ".join(words(card.title))
        offer = (card.source, title, brand_key(card.shop_name))
        if link in links or (offer[2] and offer in offers):
            continue
        links.add(link)
        offers.add(offer)
        unique.append(card)
    return unique


# Color keyword synonyms so Vietnamese product titles match canonical English colors (B + C).
# Never include bare diacritic-colliding ASCII tokens ('do' = đồ/độ, 'den' = đến/đèn, 'be' = bé);
# diacritic-aware `infer_color()` already extracts đỏ/đen/be accurately from product titles!
COLOR_SYNONYMS: dict[str, tuple[str, ...]] = {
    "olive": ("reu", "olive", "xanh reu"),
    "black": ("mau den", "black"),
    "white": ("trang", "white"),
    "beige": ("mau be", "kem", "beige", "cream"),
    "cream": ("kem", "cream", "ivory", "beige"),
    "grey": ("xam", "ghi", "grey", "gray"),
    "gray": ("xam", "ghi", "grey", "gray"),
    "brown": ("nau", "brown"),
    "navy": ("navy", "xanh than"),
    "denim": ("denim", "xanh denim", "jean", "jeans"),
    "blue": ("xanh duong", "xanh lam", "blue", "denim"),
    "green": ("xanh la", "green", "mint"),
    "red": ("mau do", "red"),
    "pink": ("hong", "pink"),
    "yellow": ("vang", "yellow"),
    "orange": ("cam", "orange"),
    "purple": ("tim", "purple"),
}

_CHILDRENSWEAR_RE = re.compile(
    r"\b(?:tre em|tre nho|be gai|be trai|cho be|quan ao be|so sinh|thieu nhi|hoc sinh tieu hoc|"
    r"baby|babies|toddler[s]?|kid[s]?|child(?:ren)?|infant[s]?|junior[s]?|youth|grade school|"
    r"little (?:boys?|girls?)|boys|girls)\b"
)


def is_unrequested_childrenswear(title: str, query: str) -> bool:
    """Reject kids'/baby apparel & footwear unless the user explicitly asked for children's items."""
    q_norm = _pad_tokens(query)
    if _CHILDRENSWEAR_RE.search(q_norm):
        return False
    t_norm = _pad_tokens(title)
    return bool(_CHILDRENSWEAR_RE.search(t_norm))


_COMPATIBLE_COLORS: dict[str, frozenset[str]] = {
    "blue": frozenset({"blue", "navy", "denim"}),
    "navy": frozenset({"navy", "blue"}),
    "denim": frozenset({"denim", "blue", "navy"}),
    "grey": frozenset({"grey", "gray"}),
    "gray": frozenset({"grey", "gray"}),
    "beige": frozenset({"beige", "cream"}),
    "cream": frozenset({"cream", "beige", "white"}),
    "olive": frozenset({"olive", "green"}),
    "green": frozenset({"green", "olive"}),
}


# Core garment subtype tokens — matched on whole-word boundaries so e.g. "mu" never matches "muon"/"mua"
SUBTYPE_TOKENS = {
    "bomber",
    "hoodie",
    "blazer",
    "cardigan",
    "denim",
    "polo",
    "thun",
    "so mi",
    "linen",
    "jean",
    "jeans",
    "cargo",
    "chan vay",
    "quan tay",
    "quan au",
    "trouser",
    "trousers",
    "midi",
    "sneaker",
    "sneakers",
    "trainer",
    "trainers",
    "giay the thao",
    "loafer",
    "boots",
    "boot",
    "tote",
    "balo",
    "kinh",
    "that lung",
    "mu",
}

_SNEAKER_TERMS = ("sneaker", "sneakers", "trainer", "trainers", "giay the thao")
_TROUSER_TERMS = ("quan tay", "quan au", "trouser", "trousers", "kaki", "chino", "quan dai", "quan roi")
_SUBTYPE_EQUIV: dict[str, tuple[str, ...]] = {
    "jean": ("jean", "jeans", "denim"),
    "jeans": ("jean", "jeans", "denim"),
    **{term: (*_SNEAKER_TERMS, "the thao", "running") for term in _SNEAKER_TERMS},
    "boot": ("boot", "boots"),
    "boots": ("boot", "boots"),
    "thun": ("thun", "phong", "tee", "tees", "t shirt", "tshirt"),
    "so mi": ("so mi", "shirt", "shirts"),
    "mu": ("mu", "non", "cap", "hat"),
    "balo": ("balo", "backpack"),
    "kinh": ("kinh", "sunglass", "sunglasses", "eyewear"),
    "that lung": ("that lung", "day lung", "belt"),
    "quan tay": _TROUSER_TERMS,
    "quan au": _TROUSER_TERMS,
    "trouser": _TROUSER_TERMS,
    "trousers": _TROUSER_TERMS,
    "chan vay": ("chan vay", "skirt"),
}

# Category-level words that already match via intent.category and shouldn't penalize title matching.
_CATEGORY_GENERIC_TOKENS: frozenset[str] = frozenset(
    {
        "nam",
        "nu",
        "unisex",
        "men",
        "women",
        "mau",
        "ao",
        "quan",
        "giay",
        "tui",
        "vay",
        "dam",
        "khoac",
        "jacket",
        "coat",
        "shirt",
        "shirts",
        "t-shirt",
        "tshirt",
        "tee",
        "tees",
        "top",
        "tops",
        "pants",
        "shoe",
        "shoes",
        "dress",
        "dresses",
        "bag",
        "bags",
        "hat",
        "cap",
        "mu",
        "non",
        "xach",
        "phu",
        "kien",
        "do",
        "mac",
        "di",
        "tiec",
        "lam",
        "hoc",
        "choi",
        "bien",
        "cuoi",
        "cong",
        "so",
        "mua",
        "tim",
        "budget",
        "beautiful",
        "pretty",
        "match",
        "matching",
        "your",
        "saved",
        "style",
        "styles",
        "ngay",
        "hang",
        "outfit",
        "outfits",
        "make",
        "create",
        "build",
        "phoi",
        "mix",
        "mon",
        "nay",
        "this",
        "that",
        "to",
        "or",
        "with",
        "for",
        "my",
        "san",
        "pham",
        "cho",
        "toi",
        "ban",
        "giup",
    }
)

# Common VN <-> EN fashion token synonyms so short queries match bilingual product titles.
_TOKEN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "phong": ("phong", "thun", "tee", "t-shirt", "tshirt"),
    "thun": ("thun", "phong", "tee", "t-shirt", "tshirt"),
    "len": ("len", "knit", "sweater", "wool", "cardigan"),
    "sweater": ("sweater", "len", "ni", "sweatshirt"),
    "sweatshirt": ("sweatshirt", "sweater", "ni", "hoodie"),
    "ni": ("ni", "fleece", "hoodie", "sweatshirt"),
    "jean": ("jean", "jeans", "denim"),
    "jeans": ("jean", "jeans", "denim"),
    "kaki": ("kaki", "khaki", "chino"),
    "khaki": ("kaki", "khaki", "chino"),
    "sneaker": ("sneaker", "sneakers", "the thao", "running"),
    "sneakers": ("sneaker", "sneakers", "the thao", "running"),
    "the": ("the thao", "sneaker", "sneakers", "running", "sport"),
    "thao": ("the thao", "sneaker", "sneakers", "running", "sport"),
    "somi": ("so mi", "shirt"),
    "bo": ("jean", "jeans", "denim", "bo"),
    "rong": ("rong", "oversize", "oversized", "wide", "relaxed"),
    "dep": ("dep", "sandal", "sandals", "slide"),
    "sandal": ("sandal", "sandals", "dep"),
    "balo": ("balo", "backpack"),
    "backpack": ("backpack", "balo"),
    "kinh": ("kinh", "sunglass", "sunglasses", "eyewear"),
    "vi": ("vi", "wallet", "clutch"),
    "wallet": ("wallet", "vi"),
    "short": ("short", "shorts", "dui", "ngan", "jort", "jorts"),
    "shorts": ("short", "shorts", "dui", "ngan", "jort", "jorts"),
    "dui": ("dui", "short", "shorts", "ngan"),
    "tay": ("tay", "au", "trouser", "trousers"),
    "au": ("au", "tay", "trouser", "trousers"),
}


def _pad_tokens(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", normalize_vi(text)).strip()
    return f" {cleaned} " if cleaned else " "


def compute_chip_weights(chips: list[ChipType]) -> tuple[float, float, float]:
    """
    Returns (w_price, w_rating, w_sold) summing to 1.0 (Overview §3.2 & §3.3).
    """
    if not chips:
        return (0.34, 0.33, 0.33)

    wp, wr, ws = 0.12, 0.12, 0.12
    for chip in chips:
        if chip in (ChipType.CHEAPEST, ChipType.PREMIUM):
            wp += 0.64
        elif chip == ChipType.TOP_RATED:
            wr += 0.64
        elif chip == ChipType.BEST_SELLING:
            ws += 0.64

    total = wp + wr + ws
    return (wp / total, wr / total, ws / total)


def compute_relevance(product: Product, intent: ParsedIntent) -> float:
    """
    Step 1 — Mandatory Relevance Gate R in [0, 1] (Overview §3.3).
    Ticking 'cheapest' must NEVER push a wrong category or wrong gender item to the top.
    """
    title_norm = normalize_vi(product.title)
    brand_norm = normalize_vi(product.brand or "")
    attr_blob = normalize_vi(" ".join(str(v) for v in product.attributes.values() if v is not None))
    full_blob = f"{title_norm} {brand_norm} {attr_blob}"
    padded_blob = _pad_tokens(full_blob)

    # Reject 1-char / empty noise queries when no category, brand, or semantic match exists
    if (
        not intent.category
        and not intent.brand
        and product.semantic_score is None
        and len(re.sub(r"\W+", "", intent.raw_query)) < 2
    ):
        return 0.0

    # Hard category gate
    if intent.category and product.category.lower() != intent.category.lower():
        return 0.0

    # Hard gender mismatch gate (unisex matches both male & female)
    prod_gender = str(product.attributes.get("gender") or "").lower()
    if intent.gender in ("male", "female") and prod_gender in ("male", "female") and prod_gender != intent.gender:
        return 0.0

    # Hard brand gate when explicitly requested
    brand_match = (
        brand_evidence(
            intent.brand, brand=product.brand or "", title=product.title, shop=product.shop_name or "", url=product.url
        )
        if intent.brand
        else 0.0
    )
    if intent.brand and not brand_match:
        return 0.0

    # Hard excluded-color gate (e.g. 'không phải màu đen')
    if intent.exclude_colors:
        prod_color = normalize_color(str(product.attributes.get("color") or "")) or infer_color(product.title)
        color_blob = padded_blob.replace(" thoi trang ", " ")
        for ex_col in intent.exclude_colors:
            ex_norm = normalize_color(ex_col) or ex_col.lower()
            ex_syns = COLOR_SYNONYMS.get(ex_norm, (ex_norm,))
            ex_compat = _COMPATIBLE_COLORS.get(ex_norm, frozenset({ex_norm}))
            if (prod_color and prod_color in ex_compat) or any(f" {s} " in color_blob for s in ex_syns):
                return 0.0

    # Hard subtype gate (whole-word boundaries so "mu" never matches "muon"/"mua")
    query = intent.raw_query
    if intent.is_refinement:
        query = " ".join([query, *intent.keywords_vi, *intent.keywords_en])
    if not matches_garment_scope(query, product.title, product.category):
        return 0.0
    padded_query = _pad_tokens(query)
    if (
        product.category == "bottoms"
        and not has_shorts_phrase(query)
        and (
            has_shorts_phrase(product.title)
            or bool(re.search(r"\bshort\s+jeans?\b|\bjorts?\b", _pad_tokens(product.title)))
        )
        and any(
            k in padded_query
            for k in (
                " straight ",
                " slim ",
                " wide ",
                " tailored ",
                " trouser ",
                " trousers ",
                " quan tay ",
                " quan au ",
                " quan dai ",
                " jeans ",
                " jean ",
            )
        )
    ):
        return 0.0
    if product.category == "shoes" and (intent.category == "shoes" or " samba " in padded_query):
        padded_title = _pad_tokens(product.title)
        if " samba " in padded_query and " samba " not in padded_title:
            return 0.0
        golf_shoe = any(cue in padded_title for cue in (" giay golf ", " golf shoe ", " golf shoes ", " samba golf "))
        if golf_shoe != (" golf " in padded_query):
            return 0.0
        if " samba og " in padded_query and " samba og " not in padded_title:
            return 0.0
    required_subtypes = [st for st in SUBTYPE_TOKENS if f" {st} " in padded_query]
    if required_subtypes:
        matches_any = any(
            any(f" {eq} " in padded_blob for eq in _SUBTYPE_EQUIV.get(st, (st,))) for st in required_subtypes
        )
        if not matches_any:
            return 0.0

    # Explicit subcategory exclusion & wearing context gate (occasion, climate, multipack)
    if intent.exclude_subcategories:
        prod_subcat = str(
            product.attributes.get("subcategory") or infer_subcategory(product.title, product.category)
        ).lower()
        if prod_subcat in {s.lower() for s in intent.exclude_subcategories}:
            return 0.0

    ctx_ok, ctx_bonus = check_context_compatibility(
        product,
        occasion=None if required_subtypes else intent.occasion,
        climate=None if required_subtypes else intent.climate,
        forbid_multipack=intent.forbid_multipack or intent.require_studio_ready,
    )
    if not ctx_ok:
        return 0.0

    score = 0.35 if (intent.category and product.category.lower() == intent.category.lower()) else 0.15
    score += ctx_bonus

    # Keyword matching on title + attributes
    keywords = [normalize_vi(k) for k in [*intent.keywords_vi, *intent.keywords_en] if k and len(k.strip()) >= 2]
    if keywords:
        token_set = {tok for kw in keywords for tok in kw.replace("giay the thao", "sneaker").split() if len(tok) >= 2}
        generic = _CATEGORY_GENERIC_TOKENS | {"brand", "local", "thuong", "hieu", "thoi", "trang"}
        generic |= set(_pad_tokens(intent.brand or "").split())
        if intent.category != "shoes":
            generic |= {"dep"}
        specific_tokens = [
            t for t in token_set if t not in generic and (not intent.brand or brand_key(t) != brand_key(intent.brand))
        ]
        if specific_tokens:
            matched_tokens = [
                t
                for t in specific_tokens
                if any(f" {alias} " in padded_blob for alias in _SUBTYPE_EQUIV.get(t, _TOKEN_SYNONYMS.get(t, (t,))))
            ]
            matched = len(matched_tokens)
            ratio = matched / len(specific_tokens)
            score += 0.45 * ratio
            # General syllable-collision guard (zero hardcoded query rules):
            # When no category/brand matched and a multi-token phrase only collided on a 2-letter syllable
            # (e.g. "ba" matching "ba lỗ" when searching "ba beo"), reject the weak partial hit unless
            # vector similarity strongly confirms relevance.
            only_short_syllable_hit = (
                not intent.category
                and not intent.brand
                and len(specific_tokens) >= 2
                and matched > 0
                and ratio < 0.75
                and all(len(t) <= 2 for t in matched_tokens)
                and not (product.semantic_score is not None and product.semantic_score >= 0.55)
            )
            if only_short_syllable_hit:
                score *= 0.35
            # Penalize heavily if zero specific item tokens match — UNLESS a required subtype or strong vector match passed
            elif (
                matched == 0
                and not required_subtypes
                and not (product.semantic_score is not None and product.semantic_score >= 0.45)
            ):
                score *= 0.4
        else:
            score += 0.30
    else:
        score += 0.30

    # Fuse vector semantic similarity into relevance so pgvector/embedding matches survive & rank properly
    if product.semantic_score is not None and product.semantic_score > 0:
        sem_base = 0.25 if (intent.category and product.category.lower() == intent.category.lower()) else 0.15
        semantic_rel = sem_base + 0.65 * product.semantic_score
        score = max(score, semantic_rel)

    # Attribute bonuses
    if intent.gender:
        if prod_gender == intent.gender:
            score += 0.08
        elif prod_gender == "unisex":
            score += 0.04

    if intent.color:
        req_color = normalize_color(intent.color) or intent.color.lower()
        syns = COLOR_SYNONYMS.get(req_color, (req_color,))
        allowed = _COMPATIBLE_COLORS.get(req_color, frozenset({req_color}))
        title_color = infer_color(product.title)
        attr_color = normalize_color(str(product.attributes.get("color") or ""))
        color_blob = padded_blob.replace(" thoi trang ", " ")
        is_uncolored_blue_denim = (
            req_color == "blue"
            and title_color is None
            and product.category == "bottoms"
            and any(tok in _pad_tokens(product.title) for tok in (" jean ", " jeans ", " denim "))
        )
        explicit_conflict = title_color is not None and title_color not in allowed
        color_matches = not explicit_conflict and (
            (title_color in allowed if title_color else False)
            or (attr_color in allowed if attr_color else False)
            or any(f" {s} " in color_blob for s in syns)
        )
        if color_matches:
            score += 0.14
        elif is_uncolored_blue_denim:
            score += 0.04
        else:
            # Strict color match on pass 1 so wrong-colored items never masquerade as exact matches;
            # if 0 items match that color, orchestrator's Relaxation Step 1 cleanly drops color and notifies the user.
            return 0.0

    if intent.material and normalize_vi(intent.material) in full_blob:
        score += 0.06

    if brand_match:
        score += 0.08 * brand_match

    return max(0.0, min(1.0, round(score, 4)))


def build_why_recommended(product: Product, intent: ParsedIntent) -> str:
    """Strictly factual recommendation line built only from verified source fields (Overview §3.5)."""
    parts: list[str] = []
    if product.rating and product.rating_count > 0:
        parts.append(f"{product.rating:.1f}★ ({product.rating_count:,} đánh giá)".replace(",", "."))
    if product.sold_count >= 100:
        parts.append(f"đã bán {product.sold_count:,}".replace(",", "."))
    if product.shop_badge:
        parts.append(product.shop_badge)
    if intent.price_max and product.price <= intent.price_max:
        parts.append(f"trong ngân sách ≤ {intent.price_max // 1000}k")
    if not parts:
        parts.append(f"Phù hợp từ {product.shop_name}")
    return " · ".join(parts[:3])


class RankingEngine:
    """
    B8: Two-stage Relevance Gate + Multi-criteria Bayesian/Chip Ranking Engine (Overview §3.3).
    """

    def rank(
        self,
        products: list[Product],
        intent: ParsedIntent,
        relevance_threshold: float = RELEVANCE_THRESHOLD,
        sort_by: str = "relevance",
        diagnostics: dict[str, object] | None = None,
    ) -> list[ProductCard]:
        # Step 1: Hard price & source filter + Mandatory Relevance Gate
        relevant: list[tuple[Product, float]] = []
        dropped = {
            "invalid_price": 0,
            "title_category_mismatch": 0,
            "unrequested_intimate": 0,
            "unrequested_childrenswear": 0,
            "source_filter": 0,
            "price_out_of_range": 0,
            "below_relevance_threshold": 0,
        }
        for p in products:
            # Recheck old indexed/cached rows as well as new connector results.
            if p.price <= 0 or p.currency.upper() != "VND":
                dropped["invalid_price"] += 1
                continue
            if is_unrequested_intimate_or_swim(p.title, intent.raw_query):
                dropped["unrequested_intimate"] += 1
                continue
            if is_unrequested_childrenswear(p.title, intent.raw_query):
                dropped["unrequested_childrenswear"] += 1
                continue
            if classify_fashion_title(p.title) != p.category:
                dropped["title_category_mismatch"] += 1
                continue
            if intent.include_sources and p.source not in intent.include_sources:
                dropped["source_filter"] += 1
                continue
            if intent.exclude_sources and p.source in intent.exclude_sources:
                dropped["source_filter"] += 1
                continue
            if intent.price_min is not None and p.price < intent.price_min:
                dropped["price_out_of_range"] += 1
                continue
            if intent.price_max is not None and p.price > intent.price_max:
                dropped["price_out_of_range"] += 1
                continue

            rel = compute_relevance(p, intent)
            if rel >= relevance_threshold:
                relevant.append((p, rel))
            else:
                dropped["below_relevance_threshold"] += 1

        if diagnostics is not None:
            diagnostics["input_count"] = len(products)
            diagnostics["kept_after_gate"] = len(relevant)
            diagnostics["dropped"] = {k: v for k, v in dropped.items() if v > 0}

        if not relevant:
            return []

        # Compute normalization bounds + per-category Bayesian prior m (Review #10 / Overview §3.3)
        prices = [p.price for p, _ in relevant]
        min_price, max_price = min(prices), max(prices)
        price_span = max(1, max_price - min_price)
        max_sold = max(1, max(p.sold_count for p, _ in relevant))
        log_max_sold = math.log1p(max_sold)

        cat_ratings: dict[str, list[float]] = {}
        for p, _ in relevant:
            if p.rating is not None and p.rating_count > 0:
                cat_ratings.setdefault(p.category.lower(), []).append(p.rating)
        category_priors: dict[str, float] = {
            cat: max(3.8, min(4.9, sum(vals) / len(vals))) for cat, vals in cat_ratings.items() if len(vals) >= 3
        }

        wp, wr, ws = compute_chip_weights(intent.chips)
        is_premium = ChipType.PREMIUM in intent.chips
        now = datetime.now(UTC)

        cards: list[ProductCard] = []
        for p, rel in relevant:
            # S_price in [0, 1]
            norm_price = (p.price - min_price) / price_span
            if is_premium:
                s_price = 0.65 * norm_price + (0.35 if p.is_official_shop else 0.0)
            else:
                # Default & cheapest prefer lower price
                s_price = 1.0 - norm_price

            # Bayesian adjusted rating using per-category prior m (fallback BAYESIAN_M = 4.5)
            n = p.rating_count
            prior_m = category_priors.get(p.category.lower(), BAYESIAN_M)
            rating_val = p.rating if p.rating is not None else prior_m
            bayesian_rating = ((BAYESIAN_C * prior_m) + (rating_val * n)) / (BAYESIAN_C + n)
            s_rating = max(0.0, min(1.0, (bayesian_rating - 3.5) / 1.5))

            # Log-scaled sold count in [0, 1]; official local brand storefronts don't publish sold_count via
            # Shopify/Haravan/WooCommerce JSON APIs, so give them a neutral prior when no chip overrides ranking.
            if p.sold_count > 0 and log_max_sold > 0:
                s_sold = math.log1p(p.sold_count) / log_max_sold
            elif p.is_official_shop and ChipType.BEST_SELLING not in intent.chips:
                s_sold = 0.45
            else:
                s_sold = 0.0

            # Overview §3.3 core formula: score = R * (w_p * S_price + w_r * S_rating + w_s * S_sold)
            color = normalize_color(str(p.attributes.get("color") or "")) or infer_color(p.title)
            color_fit = 0.0
            if color and (not intent.color or color == intent.color):
                if color in intent.avoided_colors and color != intent.color:
                    color_fit = -0.08
                elif color in intent.preferred_colors:
                    color_fit = 0.06
            raw_sizes = p.attributes.get("sizes")
            size_fit = bool(
                intent.size
                and isinstance(raw_sizes, list)
                and any(str(size).strip().casefold() == intent.size.casefold() for size in raw_sizes)
            )
            style = str(p.attributes.get("style") or "")
            style_fit = style in intent.preferred_styles and (not intent.style or style == intent.style)
            preference = color_fit + 0.03 * size_fit + 0.02 * (p.source in intent.preferred_sources) + 0.03 * style_fit
            final_score = round(max(0.0, rel * (wp * s_price + wr * s_rating + ws * s_sold + preference)), 4)

            fetched = p.fetched_at if p.fetched_at.tzinfo else p.fetched_at.replace(tzinfo=UTC)
            updated_mins = max(0, int((now - fetched).total_seconds() // 60))

            cards.append(
                ProductCard(
                    id=p.id,
                    source=p.source,
                    external_id=p.external_id,
                    title=p.title,
                    brand=p.brand,
                    category=p.category,
                    price=p.price,
                    original_price=p.original_price,
                    currency=p.currency,
                    rating=p.rating,
                    rating_count=p.rating_count,
                    sold_count=p.sold_count,
                    shop_name=p.shop_name,
                    shop_badge=p.shop_badge,
                    url=p.url,
                    affiliate_url=p.affiliate_url,
                    images=normalize_product_images(p.images),
                    attributes=p.attributes,
                    why_recommended=build_why_recommended(p, intent),
                    relevance_score=rel,
                    final_score=final_score,
                    fetched_at=fetched,
                    updated_minutes_ago=updated_mins,
                )
            )

        if sort_by == "price_asc":
            cards.sort(key=lambda c: (c.price, -c.final_score))
        elif sort_by == "price_desc":
            cards.sort(key=lambda c: (-c.price, -c.final_score))
        elif sort_by == "rating":
            cards.sort(key=lambda c: (-(c.rating or 0.0), -c.rating_count))
        elif sort_by == "sold":
            cards.sort(key=lambda c: (-c.sold_count, -c.final_score))
        else:
            cards.sort(key=lambda c: (-c.final_score, -c.sold_count))

        return cards
