from __future__ import annotations

import re
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from bs4.element import Tag

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, infer_style
from app.connectors.search_query import build_live_product_query
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

_STORE = "https://historesaigon.vn"
_SHOE_BRANDS = {"adidas", "nike"}
_PRODUCT_PATH = re.compile(r"/[a-z0-9]+(?:-[a-z0-9]+)+/?")
_VND_PRICE = re.compile(r"\b(\d{1,3}(?:\.\d{3})+|\d+)\s*(?:₫|đ|VND)", re.IGNORECASE)


def _price(node: Tag | None) -> int:
    match = _VND_PRICE.search(node.get_text(" ", strip=True)) if node else None
    return int(match[1].replace(".", "")) if match else 0


class HiStoreConnector(BaseConnector):
    """Read public footwear search results from Hí Store, a Vietnamese retailer."""

    name = "hi_store"
    source = ProductSource.LOCAL_BRAND

    def __init__(self, enabled: bool, timeout_seconds: float):
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        brand = normalize_vi(intent.brand or "")
        if (
            not self.is_enabled
            or intent.category not in {None, "shoes"}
            or (intent.category is None and brand not in _SHOE_BRANDS)
            or self.source in intent.exclude_sources
            or (intent.include_sources and self.source not in intent.include_sources)
        ):
            return []
        query = build_live_product_query(intent, keyword_limit=2) if intent.keywords_vi else intent.raw_query.strip()
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.get(f"{_STORE}/search", params={"q": query})
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        products: dict[str, Product] = {}
        for card in soup.select(".search-main .products-view-grid .item_product_main"):
            link = card.select_one("h3.product-name a[href]")
            if link is None or not card.select_one("form[action='/cart/add'] button.btn-cart:not([disabled])"):
                continue
            path = str(link.get("href") or "")
            if not _PRODUCT_PATH.fullmatch(path) or path in products:
                continue
            title = link.get_text(" ", strip=True)
            title = re.sub(r"^\d+\s*-\s*", "", title)
            if classify_fashion_title(title) != "shoes" or (brand and f" {brand} " not in f" {normalize_vi(title)} "):
                continue
            current = card.select_one(".price-box .compare-price3") or card.select_one(".price-box .price")
            price = _price(current)
            if (
                not price
                or (intent.price_min is not None and price < intent.price_min)
                or (intent.price_max is not None and price > intent.price_max)
            ):
                continue

            image = card.select_one("img")
            src = str(image.get("data-src") or image.get("src") or "") if image else ""
            src = urljoin(_STORE, src) if src else ""
            original = _price(card.select_one(".price-box .compare-price"))
            external_id = f"hi-store-{path.strip('/')}"
            products[path] = Product(
                id=f"{self.source.value}:{external_id}",
                source=self.source,
                external_id=external_id,
                title=title,
                brand=intent.brand,
                category="shoes",
                attributes={"gender": infer_gender(title), "color": infer_color(title), "style": infer_style(title)},
                price=price,
                original_price=original if original > price else None,
                shop_name="Hí Store",
                shop_badge="Nhà bán lẻ",
                url=urljoin(_STORE, path),
                images=[src] if src.startswith("https://") else [],
            )
            if len(products) >= limit:
                break
        return list(products.values())
