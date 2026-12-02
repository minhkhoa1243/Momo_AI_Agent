"""Scalable Write-Time Fashion Context Enrichment & Multi-Pack / Clean-Image Detection.

Powered primarily by Google AI Studio Gemini API (`gemini-2.5-flash` structured batch tagging)
with fast deterministic Vietnamese/English rules so every ingested/updated product carries:
- `subcategory`: fine-grained garment type (40+ canonical values)
- `occasions`: list of valid wearing occasions (`work`, `casual`, `date`, `party`, `sport`, `beach`, `cold_weather`)
- `climate`: suitable weather (`hot`, `mild`, `cold`, `all_season`)
- `formality_level`: integer 1..5
- `is_multipack`: True for multi-packs / color-sets ("combo 3 áo", "set 4 màu", "lố 5 đôi") that break paper-doll Shuffle
- `studio_clean_image`: best candidate URL in `product.images[]` for solo flat-lay cutout
- `content_hash`: SHA-256 fingerprint of semantic fields so incremental sync skips unchanged embeddings/tags
- `search_context_doc`: rich bilingual VI+EN document used for `gemini-embedding-001` vector indexing
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field

from app.connectors.normalizers import (
    infer_color,
    infer_gender,
    infer_material,
    infer_style,
    normalize_color,
    normalize_style,
)
from app.providers.database import normalize_vi
from app.providers.llm import LLMProvider
from app.schemas.product import Product

logger = logging.getLogger(__name__)

# Multi-pack / bundle / full 2-piece co-ord set patterns that produce stacked or full-outfit images
_MULTIPACK_RE = re.compile(
    r"\b(?:"
    r"combo\s*[2-9]\d*|"
    r"set\s*[2-9]\d*\s*(?:ao|quan|vay|doi|chiec|cai|mon)|"
    r"set\s*(?:bo|do|ao\s+quan|quan\s+ao|2\s*mon)|"
    r"(?:bo\s+vest|bo\s+do|do\s+bo|bo\s+quan\s+ao|bo\s+mac\s+nha|pijama|pyjama)|"
    r"lo\s*[2-9]\d*|"
    r"hop\s*[2-9]\d*|"
    r"pack\s*(?:of\s*)?[2-9]\d*|"
    r"[2-9]\s*(?:pack|ao|quan|chiec|cai)\s*(?:gia|chi|tiet kiem)|"
    r"mua\s*\d+\s*tang\s*\d+"
    r")\b"
)

# URL tokens that strongly hint at lookbook/model/banner vs solo flat-lay product shots
_CLEAN_URL_BONUS_TOKENS = ("flatlay", "flat-lay", "front", "packshot", "ghost", "product", "trang", "white", "solo")
_NOISY_URL_PENALTY_TOKENS = (
    "banner",
    "cover",
    "frame",
    "sale",
    "combo",
    "model",
    "lookbook",
    "size",
    "bang-size",
    "chart",
    "feedback",
    "review",
)

# Subcategory rules ordered from most specific to general
_SUBCATEGORY_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    # Outerwear
    ("outerwear", "blazer", ("blazer", "ao vest", "vest")),
    ("outerwear", "bomber", ("bomber", "varsity")),
    ("outerwear", "cardigan", ("cardigan", "khoac len")),
    ("outerwear", "hoodie", ("hoodie", "ao ni mu", "zip hoodie")),
    ("outerwear", "denim_jacket", ("khoac jean", "khoac denim", "denim jacket", "trucker")),
    ("outerwear", "trench_coat", ("mang to", "trench coat", "overcoat", "ao da")),
    ("outerwear", "windbreaker", ("khoac gio", "windbreaker", "chong nang", "uv", "parka", "ao phao", "puffer")),
    # Tops
    ("tops", "tank_top", ("ba lo", "sat nach", "tank top", "tanktop", "croptop hai day", "hai day")),
    ("tops", "linen_shirt", ("so mi dui", "so mi linen", "linen shirt")),
    ("tops", "dress_shirt", ("so mi cong so", "so mi dai tay", "oxford", "dress shirt", "so mi")),
    ("tops", "polo", ("polo", "ao co be")),
    ("tops", "sweater", ("sweater", "sweatshirt", "ao len", "det kim", "knit", "co lo", "turtleneck")),
    ("tops", "blouse", ("blouse", "ao kieu", "peplum", "co no")),
    ("tops", "t_shirt", ("ao thun", "ao phong", "t shirt", "tee", "boxy", "baby tee")),
    # Bottoms
    ("bottoms", "shorts", ("quan short", "quan dui", "quan ngan", "shorts", "short kaki", "short jean", "boardshort")),
    ("bottoms", "jogger_sweatpants", ("jogger", "quan ni", "sweatpants", "quan the thao", "legging", "biker short")),
    ("bottoms", "pleated_skirt", ("chan vay xep ly", "pleated skirt", "tennis skirt")),
    (
        "bottoms",
        "midi_skirt",
        ("chan vay dai", "chan vay midi", "chan vay chu a", "chan vay but chi", "skirt", "chan vay"),
    ),
    ("bottoms", "trousers", ("quan tay", "quan au", "trousers", "slacks", "pleated pants", "quan ong suong")),
    ("bottoms", "chinos", ("chino", "chinos", "quan kaki dai", "quan kaki")),
    ("bottoms", "cargo_pants", ("cargo", "tui hop")),
    ("bottoms", "jeans", ("jean", "jeans", "denim", "quan bo")),
    # Dresses
    ("dresses", "evening_dress", ("dam da hoi", "dam du tiec", "vay di tiec", "gown", "cocktail dress")),
    ("dresses", "midi_dress", ("vay midi", "dam midi", "midi dress", "dam cong so", "vay lien")),
    ("dresses", "mini_dress", ("dam ngan", "vay ngan", "mini dress", "babydoll", "sundress", "maxi", "dam", "vay")),
    # Shoes
    (
        "shoes",
        "flip_flops",
        ("dep le", "dep xo ngon", "dep lao", "tong", "flip flop", "slides", "dep quai ngang", "crocs"),
    ),
    ("shoes", "sandals", ("sandal", "sandals", "giay xang dan")),
    ("shoes", "loafers", ("loafer", "loafers", "giay luoi", "penny loafer", "moccasin")),
    ("shoes", "dress_shoes", ("oxford", "derby", "giay tay", "brogue")),
    ("shoes", "heels", ("cao got", "giay got", "slingback", "pumps", "mary jane", "heels", "bup be")),
    ("shoes", "boots", ("boot", "boots", "chelsea", "combat boot")),
    ("shoes", "running_shoes", ("giay chay bo", "running", "giay the thao", "gym", "training")),
    ("shoes", "sneakers", ("sneaker", "sneakers", "canvas", "chuck", "stan smith", "classic", "giay")),
    # Bags
    ("bags", "backpack", ("balo", "backpack")),
    ("bags", "tote_bag", ("tui tote", "tote", "canvas bag")),
    ("bags", "crossbody_bag", ("deo cheo", "crossbody", "shoulder bag", "tui xach", "handbag", "clutch")),
    # Accessories
    ("accessories", "cap", ("mu luoi trai", "non ket", "cap", "bucket", "beanie", "mu", "non")),
    ("accessories", "sunglasses", ("kinh mat", "kinh ram", "sunglass", "sunglasses", "eyewear", "gong kinh")),
    ("accessories", "necklace", ("day chuyen", "vong co", "necklace", "pendant")),
    ("accessories", "belt", ("that lung", "day nit", "belt")),
]

# Subcategory -> (formality 1..5, occasions, climates)
_SUBCATEGORY_CONTEXT_DEFAULTS: dict[str, tuple[int, list[str], list[str]]] = {
    "blazer": (4, ["work", "date", "party"], ["mild", "cold", "all_season"]),
    "trench_coat": (4, ["work", "date", "party", "cold_weather"], ["cold", "mild"]),
    "cardigan": (3, ["casual", "work", "date", "cold_weather"], ["mild", "cold"]),
    "bomber": (3, ["casual", "date", "cold_weather"], ["mild", "cold"]),
    "hoodie": (2, ["casual", "sport", "cold_weather"], ["cold", "mild"]),
    "denim_jacket": (3, ["casual", "date", "cold_weather"], ["mild", "cold"]),
    "windbreaker": (2, ["casual", "sport", "cold_weather"], ["mild", "cold", "all_season"]),
    "tank_top": (1, ["sport", "beach", "casual"], ["hot"]),
    "linen_shirt": (3, ["casual", "work", "date", "beach"], ["hot", "mild"]),
    "dress_shirt": (4, ["work", "date", "party"], ["all_season", "hot", "mild"]),
    "polo": (3, ["work", "casual", "date", "sport"], ["hot", "mild", "all_season"]),
    "sweater": (3, ["casual", "work", "date", "cold_weather"], ["cold", "mild"]),
    "blouse": (4, ["work", "date", "party"], ["hot", "mild", "all_season"]),
    "t_shirt": (2, ["casual", "sport", "beach"], ["hot", "mild", "all_season"]),
    "shorts": (1, ["casual", "sport", "beach"], ["hot"]),
    "jogger_sweatpants": (1, ["sport", "casual"], ["mild", "cold"]),
    "pleated_skirt": (3, ["casual", "date"], ["hot", "mild"]),
    "midi_skirt": (4, ["work", "date", "party"], ["all_season", "hot", "mild"]),
    "trousers": (4, ["work", "date", "party"], ["all_season", "hot", "mild", "cold"]),
    "chinos": (4, ["work", "casual", "date"], ["all_season", "hot", "mild"]),
    "cargo_pants": (2, ["casual"], ["all_season", "mild"]),
    "jeans": (3, ["casual", "date"], ["all_season", "mild", "cold"]),
    "evening_dress": (5, ["party", "date"], ["all_season"]),
    "midi_dress": (4, ["work", "date", "party"], ["hot", "mild", "all_season"]),
    "mini_dress": (3, ["casual", "date", "party", "beach"], ["hot", "mild"]),
    "flip_flops": (1, ["beach", "casual"], ["hot"]),
    "sandals": (2, ["casual", "beach"], ["hot", "mild"]),
    "loafers": (4, ["work", "date", "party", "casual"], ["all_season"]),
    "dress_shoes": (5, ["work", "party", "date"], ["all_season"]),
    "heels": (5, ["party", "date", "work"], ["all_season"]),
    "boots": (4, ["date", "party", "casual", "cold_weather"], ["mild", "cold"]),
    "running_shoes": (1, ["sport", "casual"], ["all_season"]),
    "sneakers": (3, ["casual", "date", "work", "sport"], ["all_season"]),
    "backpack": (2, ["casual", "work", "sport"], ["all_season"]),
    "tote_bag": (3, ["casual", "work"], ["all_season"]),
    "crossbody_bag": (4, ["date", "party", "casual", "work"], ["all_season"]),
    "cap": (2, ["casual", "sport", "beach"], ["hot", "all_season"]),
    "sunglasses": (3, ["casual", "date", "beach"], ["hot", "all_season"]),
    "necklace": (4, ["date", "party", "work", "casual"], ["all_season"]),
    "belt": (4, ["work", "date", "party", "casual"], ["all_season"]),
}

# Explicit occasion / context rules used by Search, Chatbox, and Outfit Shuffle
OCCASION_ALIASES: dict[str, str] = {
    "office": "work",
    "work": "work",
    "cong_so": "work",
    "business": "work",
    "party": "party",
    "wedding": "party",
    "formal": "party",
    "date": "date",
    "sport": "sport",
    "gym": "sport",
    "beach": "beach",
    "vacation": "beach",
    "cold_weather": "cold_weather",
    "winter": "cold_weather",
    "school": "casual",
    "casual": "casual",
    "daily": "casual",
}

OCCASION_FORBIDDEN_SUBCATEGORIES: dict[str, frozenset[str]] = {
    "work": frozenset({"shorts", "tank_top", "flip_flops", "jogger_sweatpants", "evening_dress"}),
    "party": frozenset(
        {"shorts", "tank_top", "flip_flops", "jogger_sweatpants", "running_shoes", "windbreaker", "backpack"}
    ),
    "date": frozenset({"flip_flops", "jogger_sweatpants", "running_shoes", "windbreaker"}),
    "sport": frozenset(
        {
            "blazer",
            "trench_coat",
            "dress_shirt",
            "trousers",
            "evening_dress",
            "midi_dress",
            "loafers",
            "dress_shoes",
            "heels",
        }
    ),
}


def canonical_occasion(occasion: str | None) -> str | None:
    if not occasion:
        return None
    cleaned = occasion.strip().lower()
    return OCCASION_ALIASES.get(cleaned, cleaned)


class _GeminiContextTagItem(BaseModel):
    id: str
    subcategory: str
    occasions: list[str] = Field(default_factory=list)
    climate: list[str] = Field(default_factory=list)
    formality_level: int = Field(default=3, ge=1, le=5)
    is_multipack: bool = False
    clean_image_index: int = Field(default=0, ge=0)


class _GeminiContextTagBatch(BaseModel):
    items: list[_GeminiContextTagItem] = Field(default_factory=list)


_BATCH_TAG_SYSTEM_PROMPT = """You are a fashion catalog taxonomy & context enrichment engine powered by Gemini.
For each Vietnamese/English fashion product, output canonical tags:
- subcategory: e.g. t_shirt, polo, dress_shirt, linen_shirt, blazer, bomber, hoodie, cardigan, trousers, chinos, jeans, cargo_pants, shorts, midi_skirt, pleated_skirt, evening_dress, midi_dress, sneakers, running_shoes, loafers, heels, boots, flip_flops, tote_bag, crossbody_bag, backpack, cap, sunglasses
- occasions: subset of ["work", "casual", "date", "party", "sport", "beach", "cold_weather"]
- climate: subset of ["hot", "mild", "cold", "all_season"]
- formality_level: 1 (gym/beach/home) to 5 (formal/wedding/gala)
- is_multipack: true ONLY if title sells multiple garments bundled together ("combo 3 áo", "set 4 áo", "lố 5 đôi")
- clean_image_index: index in `images` most likely to be a single solo product photo (not a banner/cover)
"""


def is_multipack_title(title: str) -> bool:
    padded = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
    return bool(_MULTIPACK_RE.search(padded))


def infer_subcategory(title: str, category: str) -> str:
    padded = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
    cat_lower = (category or "tops").lower()
    # First check rules matching product's category
    for rule_cat, subcat, phrases in _SUBCATEGORY_RULES:
        if rule_cat == cat_lower and any(f" {p} " in padded for p in phrases):
            return subcat
    # Fallback across all rules
    for _, subcat, phrases in _SUBCATEGORY_RULES:
        if any(f" {p} " in padded for p in phrases):
            return subcat
    default_by_cat = {
        "tops": "t_shirt",
        "outerwear": "bomber",
        "bottoms": "trousers",
        "dresses": "midi_dress",
        "shoes": "sneakers",
        "bags": "crossbody_bag",
        "accessories": "cap",
    }
    return default_by_cat.get(cat_lower, "t_shirt")


def select_clean_gallery_url(images: list[str], title: str = "") -> str | None:
    """
    Rank URLs in `product.images[]` without downloading bytes yet:
    On VN Haravan/Shopify/Tiki stores, `images[0]` is very often an ad banner, model lookbook,
    or 4-color fan stack, whereas `images[1]` or `images[-1]` is often the clean packshot!
    """
    usable = [u.strip() for u in images if u and u.strip().startswith(("http://", "https://"))]
    if not usable:
        return None
    if len(usable) == 1:
        return usable[0]

    multipack = is_multipack_title(title)
    best_url = usable[0]
    best_score = -999.0
    for idx, url in enumerate(usable[:8]):
        low = url.lower()
        score = 0.0
        if any(tok in low for tok in _CLEAN_URL_BONUS_TOKENS):
            score += 3.0
        if any(tok in low for tok in _NOISY_URL_PENALTY_TOKENS):
            score -= 3.5
        if idx == 0 and multipack:
            # Cover image of a multipack is almost always a multi-item stack; prefer secondary variant shot
            score -= 2.5
        elif idx == 1:
            score += 0.4
        elif idx == 0:
            score += 0.5
        if score > best_score:
            best_score = score
            best_url = url
    return best_url


def compute_product_content_hash(product: Product) -> str:
    payload = {
        "title": product.title.strip().lower(),
        "brand": (product.brand or "").strip().lower(),
        "category": product.category.strip().lower(),
        "first_images": product.images[:3],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def build_contextual_embedding_text(product: Product) -> str:
    """Rich bilingual context string for `gemini-embedding-001` so vector search understands occasion & weather."""
    attrs = product.attributes or {}
    subcat = attrs.get("subcategory") or infer_subcategory(product.title, product.category)
    occasions = ", ".join(attrs.get("occasions") or [])
    climate = ", ".join(attrs.get("climate") or [])
    style = attrs.get("style") or ""
    gender = attrs.get("gender") or "unisex"
    color = attrs.get("color") or ""
    material = attrs.get("material") or ""
    occ_vi_map = {
        "work": "đi làm công sở lịch sự",
        "casual": "đi chơi dạo phố hàng ngày",
        "date": "hẹn hò đi cafe",
        "party": "dự tiệc đám cưới sang trọng",
        "sport": "thể thao tập gym vận động",
        "beach": "đi biển mùa hè",
        "cold_weather": "đi Đà Lạt mùa đông trời lạnh thu đông",
    }
    occ_vi = ", ".join(occ_vi_map[o] for o in (attrs.get("occasions") or []) if o in occ_vi_map)
    parts = [
        product.title,
        f"thương hiệu {product.brand}" if product.brand else "",
        f"loại {product.category} {subcat}",
        f"giới tính {gender}",
        f"màu {color}" if color else "",
        f"chất liệu {material}" if material else "",
        f"phong cách {style}" if style else "",
        f"dịp mặc: {occasions} ({occ_vi})" if occasions else "",
        f"thời tiết: {climate}" if climate else "",
    ]
    return " | ".join(p for p in parts if p)


def enrich_product_deterministic(product: Product) -> Product:
    """Fast, zero-latency context enrichment applied to every product before DB upsert."""
    attrs = dict(product.attributes or {})
    title = product.title

    gender = attrs.get("gender") or infer_gender(title) or "unisex"
    color = normalize_color(attrs.get("color")) or infer_color(title)
    material = attrs.get("material") or infer_material(title)
    style = normalize_style(attrs.get("style")) if attrs.get("style") else infer_style(title)
    subcat = str(attrs.get("subcategory") or infer_subcategory(title, product.category))
    multipack = bool(attrs.get("is_multipack")) or is_multipack_title(title)

    formality, default_occ, default_climate = _SUBCATEGORY_CONTEXT_DEFAULTS.get(subcat, (3, ["casual"], ["all_season"]))

    # Refine context from explicit Vietnamese keywords in title
    norm_title = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
    occasions = list(attrs.get("occasions") or default_occ)
    climate = list(attrs.get("climate") or default_climate)

    if any(k in norm_title for k in (" cong so ", " di lam ", " office ")):
        if "work" not in occasions:
            occasions.insert(0, "work")
        formality = max(formality, 4)
    if any(k in norm_title for k in (" di tiec ", " du tiec ", " da hoi ", " cuoi ", " party ")):
        if "party" not in occasions:
            occasions.insert(0, "party")
        formality = max(formality, 4)
    if any(k in norm_title for k in (" di bien ", " beach ", " mua he ", " thoang mat ")):
        if "beach" not in occasions and subcat in {
            "linen_shirt",
            "shorts",
            "sandals",
            "mini_dress",
            "sunglasses",
            "cap",
        }:
            occasions.append("beach")
        if "hot" not in climate:
            climate.insert(0, "hot")
    if any(k in norm_title for k in (" thu dong ", " mua dong ", " ni bong ", " giu nhiet ", " len ", " phao ")):
        if "cold_weather" not in occasions:
            occasions.append("cold_weather")
        climate = ["cold", "mild"]

    clean_img = attrs.get("studio_clean_image") or select_clean_gallery_url(product.images, title)
    attrs.update(
        {
            "gender": gender,
            "color": color,
            "material": material,
            "style": style,
            "subcategory": subcat,
            "occasions": list(dict.fromkeys(occasions)),
            "climate": list(dict.fromkeys(climate)),
            "formality_level": int(attrs.get("formality_level") or formality),
            "is_multipack": multipack,
            "studio_clean_image": clean_img,
            "content_hash": compute_product_content_hash(product),
        }
    )
    if multipack and "studio_ready" not in attrs:
        attrs["studio_ready"] = False

    return product.model_copy(update={"attributes": attrs})


async def enrich_products_with_gemini_batch(
    products: list[Product],
    llm: LLMProvider | None,
    *,
    batch_size: int = 25,
) -> list[Product]:
    """
    Enrich products deterministically first, then run batched Google AI Studio Gemini (`gemini-2.5-flash`)
    structured context tagging ONLY on items that don't yet have `gemini_context_tagged=True`.
    """
    enriched = [enrich_product_deterministic(p) for p in products]
    if llm is None or llm.name in {"local-heuristic", "abstract"}:
        return enriched

    to_tag = [p for p in enriched if not p.attributes.get("gemini_context_tagged")]
    if not to_tag:
        return enriched

    by_id = {p.id: p for p in enriched}
    for idx in range(0, len(to_tag), batch_size):
        chunk = to_tag[idx : idx + batch_size]
        compact_rows = [
            {
                "id": p.id,
                "title": p.title,
                "brand": p.brand,
                "category": p.category,
                "price": p.price,
                "images": p.images[:5],
            }
            for p in chunk
        ]
        prompt = f"Tag these {len(compact_rows)} fashion products:\n{json.dumps(compact_rows, ensure_ascii=False)}"
        parsed, _ = await llm.generate_structured(
            prompt=prompt,
            response_model=_GeminiContextTagBatch,
            system_instruction=_BATCH_TAG_SYSTEM_PROMPT,
            temperature=0.0,
        )
        if parsed is None:
            continue
        for item in parsed.items:
            target = by_id.get(item.id)
            if target is None:
                continue
            attrs = dict(target.attributes)
            if item.subcategory:
                attrs["subcategory"] = item.subcategory.strip().lower()
            if item.occasions:
                attrs["occasions"] = [o.strip().lower() for o in item.occasions if o.strip()]
            if item.climate:
                attrs["climate"] = [c.strip().lower() for c in item.climate if c.strip()]
            attrs["formality_level"] = item.formality_level
            attrs["is_multipack"] = bool(attrs.get("is_multipack")) or item.is_multipack
            if target.images and 0 <= item.clean_image_index < len(target.images):
                attrs["studio_clean_image"] = target.images[item.clean_image_index]
            if attrs["is_multipack"]:
                attrs["studio_ready"] = False
            attrs["gemini_context_tagged"] = True
            by_id[item.id] = target.model_copy(update={"attributes": attrs})

    return [by_id[p.id] for p in enriched]


def check_context_compatibility(
    product: Product | Any,
    *,
    occasion: str | None = None,
    climate: str | None = None,
    min_formality: int | None = None,
    max_formality: int | None = None,
    forbid_multipack: bool = False,
) -> tuple[bool, float]:
    """
    Evaluate whether a candidate product fits the requested wearing context (occasion, weather, formality).
    Returns `(allowed, bonus_score)`. Used by RankingEngine, Chatbox, and Outfit Shuffle!
    """
    attrs = getattr(product, "attributes", None) or {}
    title = getattr(product, "title", "") or ""
    category = getattr(product, "category", "tops") or "tops"

    multipack = bool(attrs.get("is_multipack")) or is_multipack_title(title)
    if forbid_multipack and multipack:
        return False, -1.0

    subcat = str(attrs.get("subcategory") or infer_subcategory(title, category)).lower()
    formality_default, occ_default, clim_default = _SUBCATEGORY_CONTEXT_DEFAULTS.get(
        subcat, (3, ["casual"], ["all_season"])
    )
    formality = int(attrs.get("formality_level") or formality_default)
    prod_occasions = set(attrs.get("occasions") or occ_default)
    prod_climates = set(attrs.get("climate") or clim_default)

    bonus = 0.0
    occ = canonical_occasion(occasion)
    if occ:
        forbidden = OCCASION_FORBIDDEN_SUBCATEGORIES.get(occ, frozenset())
        if subcat in forbidden:
            return False, -1.0
        if occ in prod_occasions:
            bonus += 0.12
        elif occ == "work" and formality < 3:
            return False, -1.0
        elif occ == "party" and formality < 3:
            return False, -1.0

    if min_formality is not None and formality < min_formality:
        return False, -1.0
    if max_formality is not None and formality > max_formality:
        return False, -1.0

    if climate:
        clim = climate.lower()
        if clim in prod_climates or "all_season" in prod_climates:
            bonus += 0.08
        elif clim == "hot" and "cold" in prod_climates and "hot" not in prod_climates:
            return False, -1.0
        elif clim == "cold" and subcat in {"tank_top", "shorts", "flip_flops"}:
            return False, -1.0

    if attrs.get("cutout_url"):
        bonus += 0.06
    return True, round(bonus, 4)
