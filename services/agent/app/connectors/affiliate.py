from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_category
from app.connectors.search_query import build_live_product_query
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)

_SHOPEE_BRAND_STORES = {"fnos": "416042653"}
_SHOPEE_PRODUCT_PATH = re.compile(r"^(?:/product/(\d+)/(\d+)|/[^/]+-i\.(\d+)\.(\d+))/?$")


def _shopee_listing_ids(link: str) -> tuple[str, str] | None:
    try:
        url = urlsplit(link)
        if url.scheme != "https" or url.hostname not in {"shopee.vn", "www.shopee.vn"} or url.username is not None:
            return None
    except ValueError:
        return None
    match = _SHOPEE_PRODUCT_PATH.fullmatch(url.path)
    if match is None:
        return None
    return (match[1], match[2]) if match[1] is not None else (match[3], match[4])


class ShopeeAffiliateConnector(BaseConnector):
    """
    B12: Official Shopee Affiliate Open API (GraphQL + SHA256 Authorization Header).
    Activates automatically once SHOPEE_AFFILIATE_APP_ID and SHOPEE_AFFILIATE_SECRET are set.
    """

    name = "shopee_affiliate"
    source = ProductSource.SHOPEE
    ENDPOINT = "https://open-api.affiliate.shopee.vn/graphql"

    def __init__(self, app_id: str, secret: str, timeout_seconds: float = 4.5):
        self._app_id = app_id
        self._secret = secret
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._app_id and self._secret)

    def build_auth_header(self, payload: str, timestamp: int | None = None) -> str:
        ts = timestamp if timestamp is not None else int(time.time())
        factor = f"{self._app_id}{ts}{payload}{self._secret}"
        signature = hashlib.sha256(factor.encode("utf-8")).hexdigest()
        return f"SHA256 Credential={self._app_id}, Timestamp={ts}, Signature={signature}"

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        if intent.include_sources and ProductSource.SHOPEE not in intent.include_sources:
            return []
        if ProductSource.SHOPEE in intent.exclude_sources:
            return []

        keyword = build_live_product_query(intent, keyword_limit=2)
        expected_shop = _SHOPEE_BRAND_STORES.get(normalize_vi(intent.brand or ""))
        query = """
        query ProductSearch($keyword: String, $limit: Int) {
          productOfferV2(keyword: $keyword, limit: $limit) {
            nodes {
              itemId
              productName
              priceMin
              ratingStar
              sales
              shopName
              shopType
              productLink
              offerLink
              imageUrl
            }
          }
        }
        """
        payload = json.dumps({"query": query, "variables": {"keyword": keyword, "limit": limit}})
        headers = {
            "Content-Type": "application/json",
            "Authorization": self.build_auth_header(payload),
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self.ENDPOINT, content=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        offers = (body.get("data") or {}).get("productOfferV2")
        if body.get("errors") and offers is None:
            raise RuntimeError("Shopee Affiliate rejected the product search")

        nodes = (offers or {}).get("nodes") or []
        now = datetime.now(UTC)
        products: list[Product] = []
        for n in nodes:
            ext_id = str(n.get("itemId") or "")
            title = (n.get("productName") or "").strip()
            price = int(float(n.get("priceMin") or 0))
            category = classify_fashion_title(title)
            link = str(n.get("productLink") or "").strip()
            if not ext_id or price <= 0 or not category or (intent.category and category != intent.category):
                continue
            if expected_shop and _shopee_listing_ids(link) != (expected_shop, ext_id):
                continue
            products.append(
                Product(
                    id=f"shopee:{ext_id}",
                    source=ProductSource.SHOPEE,
                    external_id=ext_id,
                    title=title,
                    brand=intent.brand if expected_shop else None,
                    category=category,
                    price=price,
                    rating=float(n.get("ratingStar")) if n.get("ratingStar") else None,
                    rating_count=0,
                    sold_count=int(n.get("sales") or 0),
                    shop_name=n.get("shopName") or "Shopee Shop",
                    shop_badge="Shopee Mall" if n.get("shopType") == 1 else None,
                    url=link,
                    affiliate_url=n.get("offerLink"),
                    images=[n["imageUrl"]] if n.get("imageUrl") else [],
                    fetched_at=now,
                )
            )
        return products


class LazadaAffiliateConnector(BaseConnector):
    """B12: Lazada Open Platform Affiliate API scaffold (HMAC-SHA256 signing)."""

    name = "lazada_affiliate"
    source = ProductSource.LAZADA
    API_BASE = "https://api.lazada.vn/rest"

    def __init__(self, app_key: str, app_secret: str, timeout_seconds: float = 4.5):
        self._app_key = app_key
        self._app_secret = app_secret
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._app_key and self._app_secret)

    def sign_params(self, api_path: str, params: dict[str, str]) -> str:
        sorted_items = sorted(params.items(), key=lambda x: x[0])
        concat = api_path + "".join(f"{k}{v}" for k, v in sorted_items)
        return hmac.new(self._app_secret.encode("utf-8"), concat.encode("utf-8"), hashlib.sha256).hexdigest().upper()

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        # Ready to call /marketing/product/feed once Lazada approves publisher app_key
        logger.info("LazadaAffiliateConnector configured; awaiting approved feed endpoint mapping.")
        return []


class AccesstradeTikTokConnector(BaseConnector):
    """B12: ACCESSTRADE TikTok Shop product search connector."""

    name = "accesstrade_tiktok"
    source = ProductSource.TIKTOK_SHOP
    ENDPOINT = "https://api.accesstrade.vn/v1/tiktokshop_product_feeds"

    def __init__(self, api_token: str, timeout_seconds: float = 4.5):
        self._token = api_token
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._token)

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        if intent.include_sources and ProductSource.TIKTOK_SHOP not in intent.include_sources:
            return []
        if ProductSource.TIKTOK_SHOP in intent.exclude_sources:
            return []

        keyword = " ".join(intent.keywords_vi[:3]) or intent.raw_query
        headers = {"Authorization": f"Token {self._token}"}
        params = {"keyword": keyword, "limit": limit}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(self.ENDPOINT, params=params, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        items = data.get("data") or []
        now = datetime.now(UTC)
        products: list[Product] = []
        for raw in items[:limit]:
            ext_id = str(raw.get("product_id") or raw.get("id") or "")
            title = (raw.get("product_name") or raw.get("name") or "").strip()
            price = int(float(raw.get("price") or 0))
            category = classify_fashion_title(title)
            if not ext_id or price <= 0 or not category or (intent.category and category != intent.category):
                continue
            products.append(
                Product(
                    id=f"tiktok_shop:{ext_id}",
                    source=ProductSource.TIKTOK_SHOP,
                    external_id=ext_id,
                    title=title,
                    category=category,
                    price=price,
                    rating=float(raw.get("rating")) if raw.get("rating") else None,
                    sold_count=int(raw.get("sold_count") or 0),
                    shop_name=raw.get("shop_name") or "TikTok Shop",
                    shop_badge="TikTok Mall" if raw.get("is_mall") else None,
                    url=raw.get("product_url") or "",
                    affiliate_url=raw.get("aff_link"),
                    images=[raw["image"]] if raw.get("image") else [],
                    fetched_at=now,
                )
            )
        return products


class ApifyManagedConnector:
    """
    Offline Cloud Ingestion Adapter (B4):
    Reads normalized items from a pre-configured Apify Dataset (Shopee/Lazada/TikTok Shop)
    so cloud cron jobs avoid datacenter IP CAPTCHA blocks.
    """

    def __init__(self, api_token: str, timeout_seconds: float = 20.0):
        self._token = api_token
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._token)

    async def fetch_dataset_items(
        self,
        dataset_id: str,
        source: ProductSource,
        limit: int = 200,
    ) -> list[Product]:
        if not self.is_enabled or not dataset_id:
            return []
        url = f"https://api.apify.com/v2/datasets/{dataset_id}/items"
        params = {"token": self._token, "limit": limit, "clean": "true"}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            rows: list[dict[str, Any]] = resp.json()

        now = datetime.now(UTC)
        products: list[Product] = []
        for idx, row in enumerate(rows):
            ext_id = str(row.get("itemId") or row.get("id") or f"apify-{idx}")
            title = (row.get("title") or row.get("name") or "").strip()
            price = int(float(row.get("price") or 0))
            if not title or price <= 0:
                continue
            products.append(
                Product(
                    id=f"{source.value}:{ext_id}",
                    source=source,
                    external_id=ext_id,
                    title=title,
                    brand=row.get("brand"),
                    category=infer_category(title),
                    price=price,
                    original_price=int(float(row["originalPrice"])) if row.get("originalPrice") else None,
                    rating=float(row["rating"]) if row.get("rating") else None,
                    rating_count=int(row.get("ratingCount") or 0),
                    sold_count=int(row.get("sold") or 0),
                    shop_name=row.get("shopName") or f"{source.value.title()} Shop",
                    shop_badge=row.get("shopBadge"),
                    url=row.get("url") or "",
                    images=[row["image"]] if row.get("image") else (row.get("images") or []),
                    fetched_at=now,
                )
            )
        return products
