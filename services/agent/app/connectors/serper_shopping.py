from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, infer_material, infer_style
from app.connectors.search_query import build_live_product_query
from app.providers.api_keys import ApiKeyPool
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)

_MARKETPLACES = {
    ProductSource.SHOPEE: ("shopee.vn", "Shopee"),
    ProductSource.LAZADA: ("lazada.vn", "Lazada"),
    ProductSource.TIKTOK_SHOP: ("tiktok.com", "TikTok Shop"),
    ProductSource.TIKI: ("tiki.vn", "Tiki"),
}


def _parse_vnd_price(raw: Any) -> int:
    if isinstance(raw, (int, float)):
        return int(round(raw)) if math.isfinite(raw) else 0
    if not isinstance(raw, str):
        return 0
    currency = r"(?:₫|đ|đồng|vnd)"
    match = re.fullmatch(rf"(?:{currency}\s*)?(\d{{1,3}}(?:[.,\s]\d{{3}})+|\d+)(?:\s*{currency})?", raw.strip(), re.I)
    return int(re.sub(r"\D", "", match.group(1))) if match else 0


def _is_google_shopping_offer_link(link: str) -> bool:
    try:
        url = urlsplit(link)
        host = (url.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if host not in {"google.com", "www.google.com", "google.com.vn", "www.google.com.vn"}:
        return False
    q = (url.query or "").lower()
    return url.path.startswith("/search") and ("ibp=oshop" in q or "udm=28" in q or "tbm=shop" in q)


def _infer_source_from_link_or_shop(link: str, shop_name: str = "") -> ProductSource | None:
    if not link:
        return None
    if _is_google_shopping_offer_link(link):
        shop_low = (shop_name or "").strip().lower()
        if "shopee" in shop_low:
            return ProductSource.SHOPEE
        if "tiktok" in shop_low:
            return ProductSource.TIKTOK_SHOP
        if "lazada" in shop_low:
            return ProductSource.LAZADA
        if "tiki" in shop_low:
            return ProductSource.TIKI
        return ProductSource.LOCAL_BRAND
    return _infer_source_from_link(link)


def _infer_source_from_link(link: str) -> ProductSource | None:
    try:
        url = urlsplit(link)
        host = (url.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    if url.scheme not in {"https", "http"} or not host or url.username is not None:
        return None
    if host in {"s.shopee.vn", "shp.ee", "vn.shp.ee"} or host.endswith(".shp.ee"):
        return ProductSource.SHOPEE
    if host in {"shop-vn.tiktok.com", "shop.tiktok.com", "vt.tiktok.com"}:
        return ProductSource.TIKTOK_SHOP
    for source, (domain, _) in _MARKETPLACES.items():
        if host == domain or host.endswith(f".{domain}"):
            if source == ProductSource.TIKTOK_SHOP and not any(
                seg in url.path.lower() for seg in ("/shop/", "/view/product/", "/pdp/")
            ):
                return None
            return source
    return ProductSource.LOCAL_BRAND


class SerperShoppingConnector(BaseConnector):
    """
    Non-Affiliate multi-marketplace search via Serper.dev Google Shopping Vietnam (`gl=vn`, `hl=vi`).
    Returns Shopee, Lazada, Tiki, and Local Brand direct offers without needing affiliate approval.
    Activates automatically when `SERPER_API_KEY` is configured (2,500 free queries on free tier).
    """

    name = "serper_shopping"
    ENDPOINT = "https://google.serper.dev/shopping"

    def __init__(self, api_key: str = "", timeout_seconds: float = 4.5, *, key_pool: ApiKeyPool | None = None):
        self._api_key = (api_key or "").strip()
        self._key_pool = (
            key_pool if key_pool is not None else ApiKeyPool("serper", [self._api_key] if self._api_key else [])
        )
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return self._key_pool.total_keys > 0

    def normalize_shopping_results(
        self,
        items: list[dict[str, Any]],
        category_hint: str | None = None,
        gender_hint: str | None = None,
        limit: int = 20,
        *,
        target_source: ProductSource | None = None,
    ) -> list[Product]:
        now = datetime.now(UTC)
        out: list[Product] = []
        for raw in items:
            if len(out) >= limit:
                break
            title = (raw.get("title") or "").strip()
            link = (raw.get("link") or "").strip()
            shop = (raw.get("source") or "Online Store").strip()
            price = _parse_vnd_price(raw.get("price"))
            category = classify_fashion_title(title)
            src = _infer_source_from_link_or_shop(link, shop)
            if src is None or (target_source is not None and src != target_source):
                continue
            if price <= 0 or not category or (category_hint and category != category_hint):
                continue

            ext_id = str(raw.get("productId") or hashlib.sha1(f"{src.value}:{link}".encode()).hexdigest()[:12])
            img = raw.get("imageUrl") or raw.get("thumbnail")
            rating_val = raw.get("rating")
            rating_cnt = raw.get("ratingCount")

            out.append(
                Product(
                    id=f"{src.value}:serper-{ext_id}",
                    source=src,
                    external_id=f"serper-{ext_id}",
                    title=title,
                    brand=None,
                    category=category,
                    attributes={
                        "gender": infer_gender(title, default=gender_hint or "unisex"),
                        "color": infer_color(title),
                        "style": infer_style(title),
                        "material": infer_material(title),
                        "via": "serper_google_shopping",
                    },
                    price=price,
                    currency="VND",
                    rating=float(rating_val) if rating_val is not None else None,
                    rating_count=int(rating_cnt or 0),
                    sold_count=0,
                    shop_name=shop,
                    shop_badge="Official Local Brand" if src == ProductSource.LOCAL_BRAND else None,
                    url=link,
                    images=[str(img)] if img else [],
                    fetched_at=now,
                )
            )
        return out

    async def fetch_by_keyword(
        self,
        query: str,
        category_hint: str | None = None,
        gender_hint: str | None = None,
        limit: int = 20,
        *,
        target_source: ProductSource | None = None,
    ) -> list[Product]:
        candidates = self._key_pool.iter_candidate_keys()
        if not candidates:
            return []
        payload = {"q": query, "gl": "vn", "hl": "vi", "num": min(limit, 40)}
        last_exc: Exception | None = None
        for key in candidates:
            headers = {
                "X-API-KEY": key,
                "Content-Type": "application/json",
            }
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(self.ENDPOINT, json=payload, headers=headers)
                    resp.raise_for_status()
                    body = resp.json()
                self._key_pool.mark_success(key)
                return self.normalize_shopping_results(
                    body.get("shopping") or [],
                    category_hint=category_hint,
                    gender_hint=gender_hint,
                    limit=limit,
                    target_source=target_source,
                )
            except Exception as exc:
                last_exc = exc
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        if last_exc is not None:
            raise last_exc
        return []

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        query = build_live_product_query(intent)
        selected = [source for source in dict.fromkeys(intent.include_sources) if source not in intent.exclude_sources]
        if intent.include_sources and not selected:
            return []

        async def lookup(source: ProductSource | None) -> list[Product]:
            search_query = f"{query} {_MARKETPLACES[source][1]}" if source in _MARKETPLACES else query
            async with asyncio.timeout(self._timeout * 0.9):
                return await self.fetch_by_keyword(
                    query=search_query,
                    category_hint=intent.category,
                    gender_hint=intent.gender,
                    limit=limit,
                    target_source=source,
                )

        if not selected:
            products = await lookup(None)
            return [p for p in products if p.source not in intent.exclude_sources]

        outcomes = await asyncio.gather(*(lookup(source) for source in selected), return_exceptions=True)
        errors = [result for result in outcomes if isinstance(result, Exception)]
        if len(errors) == len(outcomes):
            raise errors[0]
        for source, result in zip(selected, outcomes, strict=True):
            if isinstance(result, Exception):
                logger.warning("Serper Shopping failed for %s (%s)", source.value, type(result).__name__)
        return [p for result in outcomes if isinstance(result, list) for p in result]
