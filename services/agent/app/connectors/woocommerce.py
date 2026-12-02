from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html import unescape
from typing import Any

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import infer_category, infer_color, infer_gender, infer_material, infer_style
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)

_FNOS_PRODUCT = re.compile(r'<li class="wc-block-product post-(\d+)([^"]*)"[^>]*>(.*?)</li>', re.DOTALL)
_FNOS_TITLE = re.compile(
    r'<h3[^>]*class="wp-block-post-title[^"]*"[^>]*>\s*<a href="(https://fnos\.vn/san-pham/[^"]+)"[^>]*>([^<]+)</a>'
)
_FNOS_PRICE = re.compile(
    r'<bdi>\s*([\d.]+)(?:&nbsp;|\s)*<span class="woocommerce-Price-currencySymbol">(?:&#8363;|₫)</span>\s*</bdi>'
)
_FNOS_IMAGE = re.compile(r'<img\b[^>]*\bsrc="(https://fnos\.vn/wp-content/[^"]+)"')


def _fnos_shop_items(html: str) -> list[dict[str, Any]]:
    items = []
    for product_id, classes, card in _FNOS_PRODUCT.findall(html):
        if "instock" not in classes.split() or "purchasable" not in classes.split():
            continue
        title = _FNOS_TITLE.search(card)
        sale = re.search(r"<ins\b[^>]*>(.*?)</ins>", card, re.DOTALL)
        price = _FNOS_PRICE.findall(sale[1] if sale else card)
        if not title or len(price) != 1:
            continue
        image = _FNOS_IMAGE.search(card)
        items.append(
            {
                "id": product_id,
                "name": title[2],
                "permalink": title[1],
                "prices": {"price": price[0].replace(".", ""), "currency_code": "VND"},
                "images": [{"src": image[1]}] if image else [],
            }
        )
    return items


@dataclass(frozen=True)
class WooCommerceStoreConfig:
    brand_name: str
    base_url: str
    default_gender: str = "unisex"
    default_style: str = "smart_casual"


# Live-verified Vietnamese WooCommerce Store API (`/wp-json/wc/store/v1/products`, zero auth required).
DEFAULT_VN_WOOCOMMERCE_STORES: list[WooCommerceStoreConfig] = [
    WooCommerceStoreConfig("FNOS", "https://fnos.vn", default_style="street"),
    WooCommerceStoreConfig("LaForce", "https://laforce.vn", default_gender="male", default_style="formal"),
    WooCommerceStoreConfig("Gento", "https://gento.vn", default_gender="male", default_style="smart_casual"),
    WooCommerceStoreConfig("Lados", "https://lados.vn", default_gender="male", default_style="casual"),
]


def _parse_wc_price(prices: dict[str, Any], field: str) -> int:
    raw = prices.get(field)
    if raw is None or raw == "":
        return 0
    try:
        minor_unit = int(prices.get("currency_minor_unit") or 0)
        val = int(str(raw).strip())
        return int(round(val / (10**minor_unit))) if minor_unit > 0 else val
    except (ValueError, TypeError):
        return 0


class WooCommerceStoreConnector(BaseConnector):
    """Non-affiliate connector for Vietnamese fashion stores running WooCommerce Store API v1."""

    name = "woocommerce_store"
    source = ProductSource.LOCAL_BRAND

    def __init__(
        self,
        stores: list[WooCommerceStoreConfig] | None = None,
        enabled_live: bool = False,
        timeout_seconds: float = 8.0,
        *,
        brand_only: bool = False,
    ):
        self._stores = stores or DEFAULT_VN_WOOCOMMERCE_STORES
        self._enabled_live = enabled_live
        self.timeout_seconds = timeout_seconds
        self._brand_only = brand_only

    @property
    def is_enabled(self) -> bool:
        return self._enabled_live

    def normalize_products(
        self,
        store: WooCommerceStoreConfig,
        items: list[dict[str, Any]],
        limit: int = 50,
    ) -> list[Product]:
        now = datetime.now(UTC)
        out: list[Product] = []
        slug_brand = store.brand_name.lower().replace(" ", "-")

        for raw in items[:limit]:
            if raw.get("is_in_stock") is False or raw.get("is_purchasable") is False:
                continue
            ext_id = str(raw.get("id") or raw.get("slug") or "")
            title = unescape(raw.get("name") or "").strip()
            if not ext_id or not title:
                continue

            prices = raw.get("prices") or {}
            currency = str(prices.get("currency_code") or "VND").upper()
            price = _parse_wc_price(prices, "price")
            if price <= 0 or currency != "VND":
                continue
            reg = _parse_wc_price(prices, "regular_price")
            original_price = reg if reg > price else None

            images = [str(im["src"]) for im in (raw.get("images") or []) if isinstance(im, dict) and im.get("src")]
            cats = [str(c.get("name") or "") for c in (raw.get("categories") or []) if isinstance(c, dict)]
            desc = str(raw.get("short_description") or "")
            context_text = f"{title} {' '.join(cats)}"

            out.append(
                Product(
                    id=f"local_brand:{slug_brand}-{ext_id}",
                    source=ProductSource.LOCAL_BRAND,
                    external_id=f"{slug_brand}-{ext_id}",
                    title=title,
                    brand=store.brand_name,
                    category=infer_category(context_text),
                    attributes={
                        "gender": infer_gender(f"{context_text} {desc}", default=store.default_gender),
                        "color": infer_color(title) or infer_color(desc),
                        "style": infer_style(f"{context_text} {desc}", default=store.default_style),
                        "material": infer_material(f"{context_text} {desc}"),
                        "platform": "woocommerce",
                        "categories": cats[:5],
                    },
                    price=price,
                    original_price=original_price,
                    currency=currency,
                    rating=float(raw["average_rating"])
                    if raw.get("average_rating") and float(raw["average_rating"]) > 0
                    else None,
                    rating_count=int(raw.get("review_count") or 0),
                    sold_count=0,
                    shop_name=f"{store.brand_name} Official",
                    shop_badge="Official Local Brand",
                    url=str(raw.get("permalink") or f"{store.base_url.rstrip('/')}/{raw.get('slug', '')}"),
                    images=images[:5],
                    fetched_at=now,
                )
            )
        return out

    async def sync_store(
        self,
        store: WooCommerceStoreConfig,
        limit: int = 30,
        search_query: str | None = None,
    ) -> list[Product]:
        url = f"{store.base_url.rstrip('/')}/wp-json/wc/store/v1/products"
        params: dict[str, Any] = {"per_page": min(limit, 50)}
        if search_query:
            params["search"] = search_query
        if store.brand_name == "FNOS":
            params.update(
                per_page=min(limit, 20),
                _fields="id,name,permalink,prices,images,categories,is_in_stock,is_purchasable,average_rating,review_count",
            )
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
                if store.brand_name == "FNOS":
                    try:
                        async with asyncio.timeout(self.timeout_seconds * 0.4):
                            resp = await client.get(url, params=params, headers=headers)
                            resp.raise_for_status()
                            data = resp.json()
                    except (TimeoutError, httpx.HTTPError, ValueError):
                        data = []
                    if not data or not isinstance(data, list):
                        page = await client.get(f"{store.base_url}/shop/", timeout=self.timeout_seconds * 0.55)
                        page.raise_for_status()
                        data = _fnos_shop_items(page.text)
                else:
                    resp = await client.get(url, params=params, headers=headers)
                    resp.raise_for_status()
                    data = resp.json()
            if not isinstance(data, list):
                return []
            return self.normalize_products(store, data, limit=limit)
        except Exception as exc:
            logger.warning("WooCommerce sync failed for %s (%s): %s", store.brand_name, url, exc)
            return []

    async def sync_all(self, limit_per_store: int = 30) -> list[Product]:
        collected: list[Product] = []
        for store in self._stores:
            collected.extend(await self.sync_store(store, limit=limit_per_store))
        return collected

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self._enabled_live or (self._brand_only and not intent.brand):
            return []
        if intent.include_sources and ProductSource.LOCAL_BRAND not in intent.include_sources:
            return []
        if ProductSource.LOCAL_BRAND in intent.exclude_sources:
            return []
        stores = [
            store
            for store in self._stores
            if not intent.brand or normalize_vi(store.brand_name) == normalize_vi(intent.brand)
        ]
        kw = " ".join(intent.keywords_vi[:2]) or intent.raw_query
        groups = await asyncio.gather(
            *(
                self.sync_store(store, limit=min(30, max(12, limit)), search_query=None if intent.brand else kw)
                for store in stores
            )
        )
        return [
            product
            for products in groups
            for product in products
            if not intent.category or product.category == intent.category
        ][:limit]
