from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import (
    classify_fashion_title,
    infer_color,
    infer_gender,
    infer_material,
    infer_style,
)
from app.connectors.search_query import build_live_product_query
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource
from app.search_constraints import parse_vnd_price

logger = logging.getLogger(__name__)


def build_tiki_live_query(intent: ParsedIntent) -> str:
    return build_live_product_query(intent, keyword_limit=2)


class TikiPublicConnector(BaseConnector):
    """Tiki public catalog connector (non-affiliate; safe for offline sync cron & optional live lookup)."""

    name = "tiki_live"
    source = ProductSource.TIKI
    API_URL = "https://tiki.vn/api/v2/products"

    def __init__(self, enabled: bool = False, timeout_seconds: float = 4.5):
        self._enabled = enabled
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self._enabled:
            return []
        if intent.include_sources and ProductSource.TIKI not in intent.include_sources:
            return []
        if ProductSource.TIKI in intent.exclude_sources:
            return []

        query = build_tiki_live_query(intent)
        return await self.fetch_by_keyword(query=query, category_hint=intent.category, limit=limit)

    async def fetch_by_keyword(
        self,
        query: str,
        category_hint: str | None = None,
        limit: int = 20,
    ) -> list[Product]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        }
        params: dict[str, Any] = {"limit": min(limit, 40), "q": query, "page": 1}
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
            resp = await client.get(self.API_URL, params=params, headers=headers)
            if resp.status_code in (403, 429):
                logger.info("Tiki live API returned HTTP %d (WAF/rate gate); falling back cleanly.", resp.status_code)
                return []
            resp.raise_for_status()
            content_type = (resp.headers.get("content-type") or "").lower()
            if "json" not in content_type and resp.text.lstrip().startswith("<"):
                logger.info("Tiki live API returned HTML gate (%s); using indexed catalog & web search.", content_type)
                return []
            try:
                data = resp.json()
            except ValueError:
                logger.info("Tiki live API returned non-JSON payload; skipping live Tiki lookup.")
                return []

        items = data.get("data") or []
        products: list[Product] = []
        now = datetime.now(UTC)
        for raw in items[:limit]:
            pid = str(raw.get("id", ""))
            title = (raw.get("name") or "").strip()
            price = parse_vnd_price(raw.get("price"))
            category = classify_fashion_title(title)
            if not pid or price <= 0 or not category or (category_hint and category != category_hint):
                continue

            url_path = raw.get("url_path") or ""
            product_url = f"https://tiki.vn/{url_path.lstrip('/')}" if url_path else f"https://tiki.vn/p{pid}.html"
            thumb = raw.get("thumbnail_url")
            if isinstance(thumb, str) and "/cache/280x280/" in thumb:
                thumb = thumb.replace("/cache/280x280/", "/cache/750x750/")
            qty_sold = raw.get("quantity_sold") or {}
            sold_val = int(qty_sold.get("value") or 0) if isinstance(qty_sold, dict) else 0
            badges = raw.get("badges_new") or []
            is_official = any(b.get("code") in ("is_authentic", "official") for b in badges if isinstance(b, dict))
            primary_cat = str(raw.get("primary_category_name") or "")
            context_text = f"{title} {primary_cat}"

            products.append(
                Product(
                    id=f"tiki:{pid}",
                    source=ProductSource.TIKI,
                    external_id=pid,
                    title=title,
                    brand=(raw.get("brand_name") or "").strip() or None,
                    category=category,
                    attributes={
                        "source_category": primary_cat or None,
                        "gender": infer_gender(context_text),
                        "color": infer_color(title),
                        "style": infer_style(context_text),
                        "material": infer_material(title),
                    },
                    price=price,
                    original_price=parse_vnd_price(raw.get("original_price")) or price,
                    currency="VND",
                    rating=float(raw.get("rating_average")) if raw.get("rating_average") else None,
                    rating_count=int(raw.get("review_count") or 0),
                    sold_count=sold_val,
                    shop_name=(raw.get("seller_name") or "Tiki Store").strip(),
                    shop_badge="Tiki Chính Hãng" if is_official else None,
                    url=product_url,
                    images=[thumb] if thumb else [],
                    fetched_at=now,
                )
            )
        return products
