from __future__ import annotations

import re
from html import unescape
from urllib.parse import urljoin

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, infer_style
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

_SITE = "https://rvb.vn"
_CARD = re.compile(r'<a class="st" href="(/product/[a-z0-9-]+)"[^>]*>(.*?)</a>', re.DOTALL)
_TITLE = re.compile(r'<span class="st__name">([^<]+)</span>')
_PRICE = re.compile(r'<span class="st__price">([\d.,]+)\s+VND</span>')
_IMAGE = re.compile(r'<img class="st__img" src="(/assets/shop/[^"<>]+)"')


class RVBStoreConnector(BaseConnector):
    """Read exact listings and their displayed VND prices from Ranverbae's public catalog."""

    name = "rvb_store"
    source = ProductSource.LOCAL_BRAND

    def __init__(self, enabled: bool, timeout_seconds: float):
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return self._enabled

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        if not self.is_enabled or normalize_vi(intent.brand or "") not in {"rvb", "ranverbae"}:
            return []

        async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
            response = await client.get(f"{_SITE}/vi/shop")
            response.raise_for_status()

        products: list[Product] = []
        for path, card in _CARD.findall(response.text):
            name = _TITLE.search(card)
            price = _PRICE.search(card)
            if not name or not price:
                continue
            title = unescape(name[1]).strip()
            category = classify_fashion_title(title)
            price_vnd = int(re.sub(r"[^0-9]", "", price[1]) or "0")
            if not category or (intent.category and category != intent.category) or price_vnd <= 0:
                continue
            if (intent.price_min is not None and price_vnd < intent.price_min) or (
                intent.price_max is not None and price_vnd > intent.price_max
            ):
                continue
            external_id = f"rvb-{path.rsplit('/', 1)[-1]}"
            image = _IMAGE.search(card)
            products.append(
                Product(
                    id=f"local_brand:{external_id}",
                    source=self.source,
                    external_id=external_id,
                    title=title,
                    brand="RVB",
                    category=category,
                    attributes={
                        "color": infer_color(title),
                        "gender": infer_gender(title, default="unisex"),
                        "style": infer_style(title, default="street"),
                    },
                    price=price_vnd,
                    shop_name="Ranverbae (RVB)",
                    shop_badge="Official Local Brand",
                    url=urljoin(_SITE, path),
                    images=[urljoin(_SITE, unescape(image[1]))] if image else [],
                )
            )
            if len(products) >= limit:
                break

        return products
