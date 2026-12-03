import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, computed_field


class ProductSource(StrEnum):
    SHOPEE = "shopee"
    LAZADA = "lazada"
    TIKI = "tiki"
    TIKTOK_SHOP = "tiktok_shop"
    LOCAL_BRAND = "local_brand"


class MatchType(StrEnum):
    EXACT_PRODUCT = "exact_product"
    SIMILAR_STYLE = "similar_style"
    NONE = "none"


class ProductSlot(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"
    OUTERWEAR = "outerwear"
    SHOES = "shoes"
    ACCESSORY = "accessory"
    FULL_BODY = "full_body"


CATEGORY_SLOTS = {
    "tops": ProductSlot.TOP,
    "bottoms": ProductSlot.BOTTOM,
    "outerwear": ProductSlot.OUTERWEAR,
    "shoes": ProductSlot.SHOES,
    "bags": ProductSlot.ACCESSORY,
    "accessories": ProductSlot.ACCESSORY,
    "dresses": ProductSlot.FULL_BODY,
}


def product_slot(category: str, title: str = "") -> ProductSlot | None:
    if category == "dresses" and re.search(r"chân váy|\bchan vay\b|\bskirts?\b", title.casefold()):
        return ProductSlot.BOTTOM
    return CATEGORY_SLOTS.get(category)


class SlottedProduct(BaseModel):
    category: str
    title: str

    @computed_field
    @property
    def slot(self) -> ProductSlot | None:
        return product_slot(self.category, self.title)


class Product(SlottedProduct):
    """Canonical product schema shared across all connectors (Overview §10)."""

    id: str = Field(..., description="Unique ID formatted as '<source>:<external_id>'")
    source: ProductSource
    external_id: str
    title: str
    brand: str | None = None
    category: str = Field(
        ..., description="Normalized category: tops, bottoms, outerwear, dresses, shoes, bags, accessories"
    )
    attributes: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured fashion attributes: gender, color, material, fit, style, occasion, sizes, size_chart",
    )
    price: int = Field(..., ge=0, description="Current price in VND")
    original_price: int | None = Field(default=None, ge=0)
    currency: str = "VND"
    rating: float | None = Field(default=None, ge=0.0, le=5.0)
    rating_count: int = Field(default=0, ge=0)
    sold_count: int = Field(default=0, ge=0)
    shop_name: str
    shop_badge: str | None = None
    url: str
    affiliate_url: str | None = None
    images: list[str] = Field(default_factory=list)
    text_embedding: list[float] | None = None
    image_embedding: list[float] | None = None
    semantic_score: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Transient vector/hybrid retrieval similarity score in [0, 1] (not persisted to DB)",
    )
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def effective_buy_url(self) -> str:
        return self.affiliate_url or self.url

    @property
    def is_official_shop(self) -> bool:
        if not self.shop_badge:
            return self.source == ProductSource.LOCAL_BRAND
        badge = self.shop_badge.lower()
        return any(k in badge for k in ("mall", "chính hãng", "official", "trading", "local brand"))


class PriceComparisonOffer(BaseModel):
    product_id: str
    source: ProductSource
    price: int
    url: str
    shop_name: str
    shop_badge: str | None = None


class ProductGroup(BaseModel):
    """Cross-marketplace comparison cluster (Overview §3.4, §10)."""

    id: str
    canonical_title: str
    brand: str | None = None
    match_type: MatchType = MatchType.EXACT_PRODUCT
    product_ids: list[str] = Field(default_factory=list)
    match_confidence: float = Field(..., ge=0.0, le=1.0)
    min_price: int


class ProductCard(SlottedProduct):
    """UI-ready product card returned to Next.js BFF. All numbers strictly come from source data."""

    id: str
    source: ProductSource
    external_id: str
    title: str
    brand: str | None = None
    category: str
    price: int
    original_price: int | None = None
    currency: str = "VND"
    rating: float | None = None
    rating_count: int = 0
    sold_count: int = 0
    shop_name: str
    shop_badge: str | None = None
    url: str
    affiliate_url: str | None = None
    images: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(default_factory=dict)
    why_recommended: str = ""
    relevance_score: float = 0.0
    final_score: float = 0.0
    fetched_at: datetime
    updated_minutes_ago: int = 0
    price_group_id: str | None = None
    match_type: MatchType = MatchType.NONE
    price_comparison_summary: str | None = None
    other_offers: list[PriceComparisonOffer] = Field(default_factory=list)


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    chips: list[str] = Field(default_factory=list)
    price_min: int | None = Field(default=None, ge=0)
    price_max: int | None = Field(default=None, ge=0)
    sources: list[ProductSource] = Field(default_factory=list)
    category: str | None = None
    gender: str | None = None
    sort_by: str = Field(default="relevance", pattern="^(relevance|price_asc|price_desc|rating|sold)$")
    group_by_product: bool = True
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)
    locale: str = Field(default="vi", pattern="^(vi|en)$")
    fast_mode: bool = Field(
        default=False,
        description="Set True from interactive Style Studio slot rotate/search for fast catalog-only lookup",
    )


class SearchResponse(BaseModel):
    intent: dict[str, Any]
    items: list[ProductCard]
    total: int
    page: int
    page_size: int
    relaxed_constraints: list[str] = Field(default_factory=list)
    failed_sources: list[str] = Field(default_factory=list)
    latency_ms: int


class EventCreateRequest(BaseModel):
    user_id: str | None = None
    session_id: str | None = None
    type: str = Field(..., pattern="^(search|click_out|render|share|extract_url)$")
    payload: dict[str, Any] = Field(default_factory=dict)
