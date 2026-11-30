from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, infer_material, infer_style
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)


def _parse_vnd_price(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, (int, float)):
        return int(round(raw))
    text = str(raw).strip()
    m = re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d{4,9})", text)
    if not m:
        return 0
    digits = re.sub(r"[^\d]", "", m.group(1))
    return int(digits) if digits else 0


def _infer_source_from_item(source_label: str, link: str) -> ProductSource:
    s = f"{source_label} {link}".lower()
    if "shopee" in s:
        return ProductSource.SHOPEE
    if "lazada" in s:
        return ProductSource.LAZADA
    if "tiki" in s:
        return ProductSource.TIKI
    if "tiktok" in s:
        return ProductSource.TIKTOK_SHOP
    return ProductSource.LOCAL_BRAND


class SerperShoppingConnector(BaseConnector):
    """
    Non-Affiliate multi-marketplace search via Serper.dev Google Shopping Vietnam (`gl=vn`, `hl=vi`).
    Returns Shopee, Lazada, Tiki, and Local Brand direct offers without needing affiliate approval.
    Activates automatically when `SERPER_API_KEY` is configured (2,500 free queries on free tier).
    """

    name = "serper_shopping"
    ENDPOINT = "https://google.serper.dev/shopping"

    def __init__(self, api_key: str, timeout_seconds: float = 4.5):
        self._api_key = api_key
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._api_key)

    def normalize_shopping_results(
        self,
        items: list[dict[str, Any]],
        category_hint: str | None = None,
        gender_hint: str | None = None,
        limit: int = 20,
    ) -> list[Product]:
        now = datetime.now(UTC)
        out: list[Product] = []
        for raw in items[:limit]:
            title = (raw.get("title") or "").strip()
            link = (raw.get("link") or "").strip()
            price = _parse_vnd_price(raw.get("price"))
            category = classify_fashion_title(title)
            if not link or price <= 0 or not category or (category_hint and category != category_hint):
                continue

            shop = (raw.get("source") or "Online Store").strip()
            src = _infer_source_from_item(shop, link)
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
    ) -> list[Product]:
        if not self.is_enabled:
            return []
        headers = {
            "X-API-KEY": self._api_key,
            "Content-Type": "application/json",
        }
        payload = {"q": query, "gl": "vn", "hl": "vi", "num": min(limit, 40)}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self.ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        return self.normalize_shopping_results(
            body.get("shopping") or [],
            category_hint=category_hint,
            gender_hint=gender_hint,
            limit=limit,
        )

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        query = " ".join(intent.keywords_vi[:3]) or intent.raw_query
        products = await self.fetch_by_keyword(
            query=query,
            category_hint=intent.category,
            gender_hint=intent.gender,
            limit=limit,
        )
        if intent.include_sources:
            products = [p for p in products if p.source in intent.include_sources]
        if intent.exclude_sources:
            products = [p for p in products if p.source not in intent.exclude_sources]
        return products
