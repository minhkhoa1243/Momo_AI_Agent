from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title, infer_category, infer_gender
from app.connectors.search_query import build_live_product_query
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource
from app.search_constraints import matches_garment_scope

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


def parse_accesstrade_domain_campaigns(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for entry in (raw or "").replace(";", ",").split(","):
        part = entry.strip()
        if "=" not in part:
            continue
        dom, cid = part.split("=", 1)
        dom = dom.strip().lower().removeprefix("www.")
        cid = cid.strip()
        if dom and cid:
            out[dom] = cid
    return out


def build_accesstrade_deeplink(
    url: str,
    source: ProductSource,
    pub_id: str,
    tiktok_campaign_id: str = "",
    campaign_ids: dict[ProductSource, str] | None = None,
    domain_campaigns: dict[str, str] | None = None,
) -> str | None:
    """Wrap a direct marketplace or brand product URL into an AccessTrade `go.isclix.com` deep link."""
    pub = (pub_id or "").strip()
    raw = (url or "").strip()
    if not pub or not raw.startswith(("https://", "http://")):
        return None
    host = (urlsplit(raw).hostname or "").lower().removeprefix("www.")
    if not host or "go.isclix.com" in host or "google.com" in host:
        return None
    cid = ""
    if domain_campaigns:
        for dom, dom_cid in domain_campaigns.items():
            if host == dom or host.endswith(f".{dom}"):
                cid = (dom_cid or "").strip()
                break
    if not cid and campaign_ids and source in campaign_ids:
        cid = (campaign_ids.get(source) or "").strip()
    elif not cid and source == ProductSource.TIKTOK_SHOP:
        cid = (tiktok_campaign_id or "").strip()
    if cid:
        enc = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        return f"https://go.isclix.com/deep_link/v6/{pub}/{cid}?sub4=momo&url_enc={quote(enc, safe='')}"
    if source in {ProductSource.TIKI, ProductSource.SHOPEE, ProductSource.LAZADA, ProductSource.TIKTOK_SHOP}:
        return f"https://go.isclix.com/deep_link/{pub}?url={quote(raw, safe='')}&utm_source=momo"
    return None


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
    """B12: ACCESSTRADE TikTok Shop product search connector (v2 + v1 fallback)."""

    name = "accesstrade_tiktok"
    source = ProductSource.TIKTOK_SHOP
    ENDPOINT_V2 = "https://api.accesstrade.vn/v2/tiktokshop_product_feeds"
    ENDPOINT = "https://api.accesstrade.vn/v1/tiktokshop_product_feeds"

    def __init__(
        self,
        api_token: str,
        timeout_seconds: float = 6.0,
        *,
        pub_id: str = "",
        tiktok_campaign_id: str = "",
    ):
        self._token = (api_token or "").strip()
        self._timeout = timeout_seconds
        self._pub_id = (pub_id or "").strip()
        self._tiktok_campaign_id = (tiktok_campaign_id or "").strip()

    @property
    def is_enabled(self) -> bool:
        return bool(self._token)

    @staticmethod
    def _parse_money(val: Any) -> int:
        if isinstance(val, dict):
            for k in ("minimum_amount", "amount", "min_price", "maximum_amount"):
                v = val.get(k)
                if v not in (None, ""):
                    try:
                        n = int(float(v))
                        if n > 0:
                            return n
                    except (TypeError, ValueError):
                        continue
            return 0
        if val not in (None, ""):
            try:
                n = int(float(val))
                return n if n > 0 else 0
            except (TypeError, ValueError):
                return 0
        return 0

    @classmethod
    def _parse_price(cls, raw: dict[str, Any]) -> tuple[int, int | None]:
        sale = 0
        for key in ("sales_price", "product_price", "discount", "sale_price", "price"):
            sale = cls._parse_money(raw.get(key))
            if sale > 0:
                break
        orig = cls._parse_money(raw.get("original_price"))
        if sale <= 0 and orig > 0:
            sale = orig
        return sale, (orig if orig > sale else None)

    def normalize_items(self, items: list[dict[str, Any]], intent: ParsedIntent, limit: int = 20) -> list[Product]:
        now = datetime.now(UTC)
        products: list[Product] = []
        for raw in items:
            if len(products) >= limit:
                break
            if not isinstance(raw, dict):
                continue
            if raw.get("has_inventory") is False:
                continue
            ext_id = str(raw.get("product_id") or raw.get("id") or "").strip()
            title = str(raw.get("product_name") or raw.get("name") or raw.get("title") or "").strip()
            price, orig_price = self._parse_price(raw)
            category = classify_fashion_title(title)
            if not ext_id or price <= 0 or not category or (intent.category and category != intent.category):
                continue
            if intent.price_min is not None and price < intent.price_min:
                continue
            if intent.price_max is not None and price > intent.price_max:
                continue
            raw_url = str(raw.get("detail_link") or raw.get("product_url") or raw.get("url") or "").strip()
            aff_link = (
                str(raw.get("aff_link") or raw.get("affiliate_url") or raw.get("short_link") or "").strip() or None
            )
            final_url = raw_url or aff_link or ""
            if not aff_link and final_url and self._pub_id:
                aff_link = build_accesstrade_deeplink(
                    final_url, ProductSource.TIKTOK_SHOP, self._pub_id, self._tiktok_campaign_id
                )
            if not final_url:
                continue
            imgs: list[str] = []
            if raw.get("main_image_url"):
                imgs.append(str(raw["main_image_url"]).strip())
            if isinstance(raw.get("images"), list):
                imgs.extend(
                    str(u).strip()
                    for u in raw["images"]
                    if isinstance(u, str) and u.strip() and str(u).strip() not in imgs
                )
            elif not imgs and (raw.get("image") or raw.get("product_img")):
                imgs = [str(raw.get("image") or raw.get("product_img")).strip()]
            shop_obj = raw.get("shop")
            shop_name = (str(shop_obj.get("name") or "").strip() if isinstance(shop_obj, dict) else "") or str(
                raw.get("shop_name") or "TikTok Shop"
            )
            rating_val = None
            for rk in ("rating", "rating_star"):
                rv = raw.get(rk)
                if rv not in (None, ""):
                    try:
                        f = float(rv)
                        if 0 < f <= 5:
                            rating_val = f
                            break
                    except (TypeError, ValueError):
                        continue
            products.append(
                Product(
                    id=f"tiktok_shop:{ext_id}",
                    source=ProductSource.TIKTOK_SHOP,
                    external_id=ext_id,
                    title=title,
                    category=category,
                    price=price,
                    original_price=orig_price,
                    rating=rating_val,
                    sold_count=int(raw.get("units_sold") or raw.get("sold_count") or 0),
                    shop_name=shop_name,
                    shop_badge="TikTok Mall" if raw.get("is_mall") else None,
                    url=final_url,
                    affiliate_url=aff_link,
                    images=imgs,
                    fetched_at=now,
                )
            )
        return products

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        if intent.include_sources and ProductSource.TIKTOK_SHOP not in intent.include_sources:
            return []
        if ProductSource.TIKTOK_SHOP in intent.exclude_sources:
            return []

        keyword = build_live_product_query(intent, keyword_limit=3) or intent.raw_query.strip()
        if not keyword:
            return []
        headers = {"Authorization": f"Token {self._token}", "Content-Type": "application/json"}
        base_params: dict[str, Any] = {
            "title_keywords": keyword,
            "limit": min(max(limit, 10), 50),
        }
        if intent.price_min is not None:
            base_params["amount_ge"] = int(intent.price_min)
        if intent.price_max is not None:
            base_params["amount_lt"] = int(intent.price_max)

        data: dict[str, Any] = {}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for endpoint, sort_field in (
                (self.ENDPOINT_V2, "HIGH_COMMISSION_RATE"),
                (self.ENDPOINT, "units_sold"),
            ):
                try:
                    resp = await client.get(
                        endpoint,
                        params={**base_params, "sort_field": sort_field},
                        headers=headers,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    raw_data = data.get("data")
                    extracted = raw_data.get("products") if isinstance(raw_data, dict) else raw_data
                    if isinstance(extracted, list) and extracted:
                        return self.normalize_items(extracted, intent=intent, limit=limit)
                except httpx.HTTPError as exc:
                    logger.debug("AccessTrade TikTok endpoint %s failed: %s", endpoint, exc)
                    continue

        return []


class AccesstradeDatafeedsConnector(BaseConnector):
    """
    ACCESSTRADE VN Publisher Datafeeds API (`GET https://api.accesstrade.vn/v1/datafeeds`).
    Returns real direct product page URLs (`url`) and affiliate deep links (`aff_link`)
    across Shopee, Lazada, Tiki, and participating Vietnamese fashion merchants.
    """

    name = "accesstrade_datafeeds"
    ENDPOINT = "https://api.accesstrade.vn/v1/datafeeds"
    _DOMAIN_BY_SOURCE: dict[ProductSource, str] = {
        ProductSource.SHOPEE: "shopee.vn",
        ProductSource.LAZADA: "lazada.vn",
        ProductSource.TIKI: "tiki.vn",
    }

    def __init__(self, api_token: str, timeout_seconds: float = 6.0):
        self._token = (api_token or "").strip()
        self._timeout = timeout_seconds

    @property
    def is_enabled(self) -> bool:
        return bool(self._token)

    @staticmethod
    def _source_from_domain(domain: str, url: str) -> ProductSource:
        d = f"{domain} {url}".lower()
        if "shopee.vn" in d:
            return ProductSource.SHOPEE
        if "lazada.vn" in d:
            return ProductSource.LAZADA
        if "tiki.vn" in d:
            return ProductSource.TIKI
        if "tiktok.com" in d:
            return ProductSource.TIKTOK_SHOP
        return ProductSource.LOCAL_BRAND

    def normalize_rows(self, rows: list[dict[str, Any]], intent: ParsedIntent, limit: int = 20) -> list[Product]:
        now = datetime.now(UTC)
        norm_raw = normalize_vi(intent.raw_query)
        generic_tokens = {
            "ao",
            "quan",
            "giay",
            "tui",
            "vay",
            "dam",
            "mu",
            "non",
            "cho",
            "cua",
            "mau",
            "nam",
            "nu",
            "gia",
            "duoi",
            "tren",
            "shopee",
            "lazada",
            "tiki",
        }
        all_tokens = [
            tok
            for tok in re.findall(r"[a-z0-9]{2,}", normalize_vi(build_live_product_query(intent) or intent.raw_query))
            if tok not in {"cho", "cua", "mau", "nam", "nu", "gia", "duoi", "tren", "shopee", "lazada", "tiki"}
        ]
        specific_tokens = [tok for tok in all_tokens if tok not in generic_tokens]
        products: list[Product] = []
        for raw in rows:
            if len(products) >= limit:
                break
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("name") or raw.get("title") or "").strip()
            if len(title) < 4:
                continue
            norm_title = normalize_vi(title)
            if any(bad in norm_title for bad in ("ao bau", "ao con", "ao lot", "do lot", "sau sinh")) and not any(
                bad in norm_raw for bad in ("bau", "lot", "sinh")
            ):
                continue
            category = classify_fashion_title(title)
            if not category or (intent.category and category != intent.category):
                continue
            if not matches_garment_scope(intent.raw_query, title, category):
                continue
            if intent.gender in {"male", "female"}:
                inferred_g = infer_gender(title, default="unisex")
                if inferred_g not in {intent.gender, "unisex"}:
                    continue
            if specific_tokens:
                if not all(re.search(rf"\b{re.escape(tok)}\b", norm_title) for tok in specific_tokens[:2]):
                    continue
            elif all_tokens:
                if not any(re.search(rf"\b{re.escape(tok)}\b", norm_title) for tok in all_tokens):
                    continue
            discount_val = raw.get("discount")
            price_val = raw.get("price")
            try:
                orig_price = int(float(price_val or 0))
                disc_price = int(float(discount_val or 0))
            except (TypeError, ValueError):
                continue
            price = disc_price if 0 < disc_price <= (orig_price or disc_price) else orig_price
            if price <= 0:
                continue
            if intent.price_min is not None and price < intent.price_min:
                continue
            if intent.price_max is not None and price > intent.price_max:
                continue

            domain = str(raw.get("domain") or "").strip()
            raw_url = str(raw.get("url") or "").strip()
            aff_link = str(raw.get("aff_link") or "").strip() or None
            final_url = raw_url or aff_link or ""
            if not final_url:
                continue
            src = self._source_from_domain(domain, final_url)
            if intent.include_sources and src not in intent.include_sources:
                continue
            if src in intent.exclude_sources:
                continue

            ext_id = str(raw.get("product_id") or raw.get("sku") or hashlib.sha1(final_url.encode()).hexdigest()[:12])
            img = str(raw.get("image") or "").strip()
            products.append(
                Product(
                    id=f"{src.value}:at-{ext_id}",
                    source=src,
                    external_id=f"at-{ext_id}",
                    title=title,
                    category=category,
                    price=price,
                    original_price=orig_price if orig_price > price else None,
                    shop_name=str(raw.get("campaign") or raw.get("merchant") or domain or src.value),
                    url=final_url,
                    affiliate_url=aff_link,
                    images=[img] if img else [],
                    fetched_at=now,
                )
            )
        return products

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        headers = {"Authorization": f"Token {self._token}", "Content-Type": "application/json"}
        domains: list[str | None] = []
        if intent.include_sources:
            for src in intent.include_sources:
                if src in self._DOMAIN_BY_SOURCE:
                    domains.append(self._DOMAIN_BY_SOURCE[src])
            if not domains:
                return []
        else:
            domains = ["shopee.vn"]

        base_params: dict[str, Any] = {"limit": 100, "page": 1}
        if intent.price_min is not None:
            base_params["price_from"] = int(intent.price_min)
        if intent.price_max is not None:
            base_params["price_to"] = int(intent.price_max)

        rows: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for domain in domains:
                params = {**base_params, **({"domain": domain} if domain else {})}
                try:
                    resp = await client.get(self.ENDPOINT, params=params, headers=headers)
                    resp.raise_for_status()
                    body = resp.json()
                    rows.extend(body.get("data") or [])
                except httpx.HTTPError as exc:
                    logger.debug("AccessTrade datafeeds failed for %s: %s", domain, exc)
        return self.normalize_rows(rows, intent=intent, limit=limit)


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
