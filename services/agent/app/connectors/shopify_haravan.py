from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import (
    classify_fashion_title,
    infer_category,
    infer_color,
    infer_gender,
    infer_material,
    infer_style,
)
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LocalBrandConfig:
    brand_name: str
    base_url: str
    platform: str = "haravan"  # "haravan" | "sapo" | "shopify"
    collection_path: str = "/collections/all/products.json"
    default_gender: str = "unisex"
    default_style: str = "casual"


# Live-verified non-affiliate Vietnamese local brand JSON endpoints (verified 200 OK JSON on 2026-11-28).
# Haravan stores expose `/collections/all/products.json`; Sapo/Bizweb stores expose `/products.json`.
DEFAULT_VN_LOCAL_BRANDS: list[LocalBrandConfig] = [
    # Streetwear / Unisex
    LocalBrandConfig(
        "DirtyCoins", "https://dirtycoins.vn", "haravan", "/collections/all/products.json", "unisex", "street"
    ),
    LocalBrandConfig("Degrey", "https://degrey.vn", "haravan", "/collections/all/products.json", "unisex", "street"),
    LocalBrandConfig(
        "Levents", "https://levents.asia", "haravan", "/collections/all/products.json", "unisex", "street"
    ),
    LocalBrandConfig("Hades", "https://hades.vn", "haravan", "/collections/all/products.json", "unisex", "street"),
    LocalBrandConfig("Devotus", "https://devotus.vn", "haravan", "/collections/all/products.json", "unisex", "street"),
    LocalBrandConfig("SWE", "https://swe.vn", "haravan", "/collections/all/products.json", "unisex", "street"),
    LocalBrandConfig(
        "Outerity", "https://outerity.com", "haravan", "/collections/all/products.json", "unisex", "street"
    ),
    LocalBrandConfig(
        "BadHabits", "https://badhabitsstore.vn", "haravan", "/collections/all/products.json", "unisex", "street"
    ),
    LocalBrandConfig("NowSaigon", "https://nowsaigon.com", "sapo", "/products.json", "unisex", "street"),
    LocalBrandConfig("Davies", "https://davies.vn", "sapo", "/products.json", "unisex", "street"),
    LocalBrandConfig("Teelab", "https://teelab.vn", "sapo", "/products.json", "unisex", "street"),
    LocalBrandConfig("ClownZ", "https://clownz.vn", "sapo", "/products.json", "unisex", "street"),
    # Men's Casual / Smart Casual / Office
    LocalBrandConfig("Yame", "https://yame.vn", "haravan", "/collections/all/products.json", "male", "casual"),
    LocalBrandConfig(
        "160STORE", "https://www.160store.com", "haravan", "/collections/all/products.json", "male", "casual"
    ),
    LocalBrandConfig(
        "Torano", "https://torano.vn", "haravan", "/collections/all/products.json", "male", "smart_casual"
    ),
    LocalBrandConfig(
        "Icondenim", "https://icondenim.com", "haravan", "/collections/all/products.json", "male", "smart_casual"
    ),
    LocalBrandConfig(
        "Biluxury", "https://biluxury.vn", "haravan", "/collections/all/products.json", "male", "smart_casual"
    ),
    LocalBrandConfig("Aristino", "https://aristino.com", "haravan", "/collections/all/products.json", "male", "formal"),
    LocalBrandConfig(
        "Polomanor", "https://polomanor.vn", "haravan", "/collections/all/products.json", "male", "smart_casual"
    ),
    # Women's Fashion (Dresses, Tops, Bottoms)
    LocalBrandConfig("Marc", "https://marc.com.vn", "haravan", "/collections/all/products.json", "female", "casual"),
    LocalBrandConfig("Dottie", "https://dottie.vn", "haravan", "/collections/all/products.json", "female", "casual"),
    LocalBrandConfig("Mieu", "https://mieu.com.vn", "haravan", "/collections/all/products.json", "female", "casual"),
    LocalBrandConfig(
        "CoupleTX", "https://coupletx.com", "haravan", "/collections/all/products.json", "unisex", "sporty"
    ),
    # Footwear
    LocalBrandConfig("Biti's", "https://bitis.com.vn", "haravan", "/collections/all/products.json", "unisex", "sporty"),
    LocalBrandConfig("Dincox", "https://dincox.com", "haravan", "/collections/all/products.json", "unisex", "casual"),
]

STANDARD_SIZES = {"XS", "S", "M", "L", "XL", "XXL", "2XL", "3XL", "FREESIZE"}


def parse_shopify_or_haravan_price(raw_price: Any) -> int:
    """Normalize price string/number like '390000', '390000.00', or '390,000' into VND integer."""
    if raw_price is None:
        return 0
    if isinstance(raw_price, (int, float)):
        return int(round(raw_price))
    cleaned = str(raw_price).strip().replace(",", "")
    try:
        return int(round(float(cleaned)))
    except ValueError:
        digits = "".join(ch for ch in cleaned if ch.isdigit())
        return int(digits) if digits else 0


class ShopifyHaravanConnector(BaseConnector):
    """B5 (Non-Affiliate): Syncs Vietnamese local brands on Haravan, Sapo/Bizweb, and Shopify JSON APIs."""

    name = "local_brand_json"
    source = ProductSource.LOCAL_BRAND

    def __init__(
        self, brands: list[LocalBrandConfig] | None = None, timeout_seconds: float = 8.0, enabled_live: bool = False
    ):
        self._brands = brands or DEFAULT_VN_LOCAL_BRANDS
        self._by_name = {normalize_vi(brand.brand_name): brand for brand in self._brands}
        self._timeout = timeout_seconds
        self._enabled_live = enabled_live

    @property
    def is_enabled(self) -> bool:
        return self._enabled_live

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self._enabled_live or not intent.brand:
            return []
        if self.source in intent.exclude_sources or (
            intent.include_sources and self.source not in intent.include_sources
        ):
            return []
        storefront = self._by_name.get(normalize_vi(intent.brand))
        if not storefront:
            return []
        products = await self.sync_brand(storefront, limit=100, in_stock_only=True)
        return [product for product in products if not intent.category or product.category == intent.category][:limit]

    def normalize_json_products(
        self,
        brand: LocalBrandConfig,
        payload: dict[str, Any],
        limit: int = 50,
        *,
        in_stock_only: bool = False,
    ) -> list[Product]:
        """Pure transformation function supporting Haravan, Shopify, and Sapo/Bizweb JSON schemas."""
        raw_products = payload.get("products") or []
        now = datetime.now(UTC)
        results: list[Product] = []

        for item in raw_products[:limit]:
            # Shopify/Haravan use 'title' + 'handle'; Sapo/Bizweb use 'name' + 'alias'
            ext_id = str(item.get("id") or item.get("handle") or item.get("alias") or "")
            title = (item.get("title") or item.get("name") or "").strip()
            if not ext_id or not title:
                continue

            variants = [v for v in (item.get("variants") or []) if isinstance(v, dict)]
            if in_stock_only:
                available = [v for v in variants if v.get("available") is not False]
                if item.get("available") is False or (variants and not available):
                    continue
                variants = available
            prices = [parse_shopify_or_haravan_price(v.get("price")) for v in variants if isinstance(v, dict)]
            prices = [p for p in prices if p > 0]
            if prices:
                price = min(prices)
            else:
                price = parse_shopify_or_haravan_price(item.get("price_min") or item.get("price"))
            if price <= 0:
                continue

            compare_prices = [
                parse_shopify_or_haravan_price(v.get("compare_at_price")) for v in variants if isinstance(v, dict)
            ]
            top_compare = parse_shopify_or_haravan_price(item.get("compare_at_price_max"))
            if top_compare > price:
                compare_prices.append(top_compare)
            compare_prices = [p for p in compare_prices if p > price]
            original_price = max(compare_prices) if compare_prices else None

            sizes = sorted(
                {
                    str(v.get("option1") or v.get("option2") or v.get("title") or "").strip().upper()
                    for v in variants
                    if isinstance(v, dict)
                    and str(v.get("option1") or v.get("option2") or v.get("title") or "").strip().upper()
                    in STANDARD_SIZES
                }
            )
            images: list[str] = []
            for img in item.get("images") or []:
                if isinstance(img, dict) and img.get("src"):
                    images.append(str(img["src"]))
                elif isinstance(img, str) and img.startswith("http"):
                    images.append(img)
            if not images and isinstance(item.get("image"), dict) and item["image"].get("src"):
                images.append(str(item["image"]["src"]))

            handle = item.get("handle") or item.get("alias") or ext_id
            if brand.platform == "sapo" and item.get("alias"):
                product_url = f"{brand.base_url.rstrip('/')}/{str(handle).lstrip('/')}"
            else:
                product_url = f"{brand.base_url.rstrip('/')}/products/{str(handle).lstrip('/')}"

            tags = item.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]

            product_type = str(item.get("product_type") or "")
            context_text = f"{title} {product_type} {' '.join(str(t) for t in tags)}"

            category = classify_fashion_title(title) if in_stock_only else infer_category(f"{title} {product_type}")
            if not category:
                continue
            gender = infer_gender(context_text, default=brand.default_gender)
            color = infer_color(context_text)
            style = infer_style(context_text, default=brand.default_style)
            material = infer_material(context_text)

            slug_brand = brand.brand_name.lower().replace("'", "").replace(" ", "-")
            results.append(
                Product(
                    id=f"local_brand:{slug_brand}-{ext_id}",
                    source=ProductSource.LOCAL_BRAND,
                    external_id=f"{slug_brand}-{ext_id}",
                    title=title,
                    brand=brand.brand_name,
                    category=category,
                    attributes={
                        "gender": gender,
                        "color": color,
                        "style": style,
                        "material": material,
                        "sizes": sizes,
                        "tags": tags[:10],
                        "platform": brand.platform,
                        "product_type": product_type,
                    },
                    price=price,
                    original_price=original_price,
                    currency="VND",
                    rating=None,
                    rating_count=0,
                    sold_count=0,
                    shop_name=f"{brand.brand_name} Official",
                    shop_badge="Official Local Brand",
                    url=product_url,
                    images=images[:5],
                    fetched_at=now,
                )
            )
        return results

    async def sync_brand(
        self, brand: LocalBrandConfig, limit: int = 50, *, in_stock_only: bool = False
    ) -> list[Product]:
        url = f"{brand.base_url.rstrip('/')}{brand.collection_path}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
                resp = await client.get(url, params={"limit": min(limit, 100)}, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return self.normalize_json_products(brand, data, limit=limit, in_stock_only=in_stock_only)
        except Exception as exc:
            if in_stock_only:
                raise
            logger.warning("Failed syncing local brand %s (%s): %s", brand.brand_name, url, exc)
            return []

    async def sync_all(self, limit_per_brand: int = 40) -> list[Product]:
        collected: list[Product] = []
        for brand in self._brands:
            collected.extend(await self.sync_brand(brand, limit=limit_per_brand))
        return collected
