from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, infer_material, infer_style
from app.connectors.search_query import build_live_product_query
from app.connectors.shopify_haravan import parse_shopify_or_haravan_price
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource


class ShopifyStorefrontSearchConnector(BaseConnector):
    """Search the public Vietnamese Supersports catalog through Shopify Predictive Search."""

    name = "shopify_storefront"
    source = ProductSource.LOCAL_BRAND
    BASE_URL = "https://supersports.com.vn"

    def __init__(self, timeout_seconds: float = 4.5):
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return True

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if self.source in intent.exclude_sources or (
            intent.include_sources and self.source not in intent.include_sources
        ):
            return []

        query = build_live_product_query(intent)
        if not query:
            return []
        params = {
            "q": query,
            "resources[type]": "product",
            "resources[limit]": min(limit, 10),
            "resources[options][unavailable_products]": "hide",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.get(f"{self.BASE_URL}/search/suggest.json", params=params)
            response.raise_for_status()
            payload = response.json()

        products: list[Product] = []
        now = datetime.now(UTC)
        for row in payload.get("resources", {}).get("results", {}).get("products", []):
            if len(products) >= limit:
                break
            title = str(row.get("title") or "").strip()
            category = classify_fashion_title(title)
            price = parse_shopify_or_haravan_price(row.get("price"))
            row_id = str(row.get("id") or "")
            product_path = urlsplit(str(row.get("url") or ""))
            if (
                row.get("available") is not True
                or not row_id
                or price <= 0
                or not category
                or (intent.category and category != intent.category)
                or product_path.scheme
                or product_path.netloc
                or not product_path.path.startswith("/products/")
            ):
                continue

            image = str(row.get("image") or "")
            details = f"{title} {row.get('type') or ''}"
            external_id = f"supersports-{row_id}"
            original = parse_shopify_or_haravan_price(row.get("compare_at_price_min"))
            products.append(
                Product(
                    id=f"{self.source.value}:{external_id}",
                    source=self.source,
                    external_id=external_id,
                    title=title,
                    brand=str(row.get("vendor") or "").strip() or None,
                    category=category,
                    attributes={
                        "gender": infer_gender(details),
                        "color": infer_color(title),
                        "style": infer_style(details),
                        "material": infer_material(title),
                    },
                    price=price,
                    original_price=original if original > price else None,
                    currency="VND",
                    shop_name="Supersports Vietnam",
                    url=f"{self.BASE_URL}{product_path.path}",
                    images=[image] if image.startswith("https://") else [],
                    fetched_at=now,
                )
            )
        return products
