from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import infer_category, infer_color, infer_gender, infer_material, infer_style
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)


class YodyPublicConnector(BaseConnector):
    """Non-affiliate connector for Yody Vietnam's public catalog JSON API (`https://yody.vn/api/products`)."""

    name = "yody_public"
    source = ProductSource.LOCAL_BRAND
    API_URL = "https://yody.vn/api/products"

    def __init__(self, timeout_seconds: float = 8.0):
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return False

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        return []

    def normalize_payload(self, payload: dict[str, Any], limit: int = 50) -> list[Product]:
        items = payload.get("items") or []
        now = datetime.now(UTC)
        out: list[Product] = []

        for raw in items[:limit]:
            variant = raw.get("select_variant") or {}
            if not isinstance(variant, dict):
                continue
            ext_id = str(variant.get("id") or variant.get("sku") or "")
            title = (variant.get("name") or "").strip()
            price = int(variant.get("price") or 0)
            if not ext_id or not title or price <= 0:
                continue

            compare_price = int(variant.get("compare_at_price") or 0)
            original_price = compare_price if compare_price > price else None
            slug = str(variant.get("slug") or "").split("?")[0].lstrip("/")
            product_url = f"https://yody.vn/product/{slug}" if slug else "https://yody.vn"

            color_names: list[str] = []
            for pc in raw.get("product_colors") or []:
                cobj = pc.get("color") if isinstance(pc, dict) else None
                if isinstance(cobj, dict) and cobj.get("name"):
                    color_names.append(str(cobj["name"]))

            images: list[str] = []
            if variant.get("image_url"):
                images.append(str(variant["image_url"]))

            context_text = f"{title} {' '.join(color_names)}"
            out.append(
                Product(
                    id=f"local_brand:yody-{ext_id}",
                    source=ProductSource.LOCAL_BRAND,
                    external_id=f"yody-{ext_id}",
                    title=title,
                    brand="Yody",
                    category=infer_category(title),
                    attributes={
                        "gender": infer_gender(title, default="unisex"),
                        "color": infer_color(context_text),
                        "style": infer_style(title, default="casual"),
                        "material": infer_material(title),
                        "platform": "yody_api",
                    },
                    price=price,
                    original_price=original_price,
                    currency="VND",
                    rating=None,
                    rating_count=0,
                    sold_count=0,
                    shop_name="Yody Official",
                    shop_badge="Official Local Brand",
                    url=product_url,
                    images=images,
                    fetched_at=now,
                )
            )
        return out

    async def sync_catalog(self, limit: int = 40) -> list[Product]:
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=True) as client:
                resp = await client.get(self.API_URL, params={"limit": min(limit, 80)}, headers=headers)
                resp.raise_for_status()
                data = resp.json()
            return self.normalize_payload(data, limit=limit)
        except Exception as exc:
            logger.warning("Yody public catalog sync failed: %s", exc)
            return []
