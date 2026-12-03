from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from contextlib import AsyncExitStack
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import quote_plus, urlsplit

import httpx

from app.connectors.base import BaseConnector
from app.connectors.marketplace_urls import MARKETPLACES, listing_source, public_listing_url, unwrap_search_result_url
from app.connectors.normalizers import (
    classify_fashion_title,
    has_shorts_phrase,
    infer_color,
    infer_gender,
    infer_material,
    infer_style,
)
from app.connectors.search_query import build_live_product_query
from app.providers.api_keys import ApiKeyPool
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource
from app.search_constraints import brand_evidence, brand_key, matches_garment_scope, parse_vnd_price

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.connectors.agentic_extractor import AgenticWebExtractor


def _parse_rating(value: Any) -> float | None:
    """Google Shopping ratings come as 4.7, "4.7" or Vietnamese "4,7". Out-of-range values are dropped."""
    if value is None:
        return None
    try:
        rating = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return rating if 0 <= rating <= 5 else None


def _parse_count(value: Any) -> int:
    """Rating counts come as 52, "1,234", "1.2K" or "3,4 N" (nghìn); anything unreadable is 0."""
    text = str(value or "").strip().lower().replace("\u00a0", " ")
    match = re.fullmatch(r"([\d.,]+)\s*(k|n|nghìn|m|tr)?\+?", text)
    if not match:
        return 0
    number, suffix = match.groups()
    if suffix:
        try:
            base = float(number.replace(",", "."))
        except ValueError:
            return 0
        return max(0, int(base * (1_000_000 if suffix in {"m", "tr"} else 1_000)))
    digits = re.sub(r"[.,]", "", number)
    return int(digits) if digits.isdigit() else 0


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


def _resolve_shop_url(link: str, source: ProductSource, title: str, shop_name: str = "") -> str:
    """Replace Google Shopping overlay URLs (`google.com/search?ibp=oshop...`) with working direct store search URLs."""
    if not _is_google_shopping_offer_link(link):
        return link
    kw = title.strip() or shop_name.strip() or "thời trang"
    if source == ProductSource.SHOPEE:
        return f"https://shopee.vn/search?keyword={quote_plus(kw)}"
    if source == ProductSource.TIKTOK_SHOP:
        return f"https://www.tiktok.com/search?q={quote_plus(f'{kw} tiktok shop')}"
    if source == ProductSource.LAZADA:
        return f"https://www.lazada.vn/catalog/?q={quote_plus(kw)}"
    if source == ProductSource.TIKI:
        return f"https://tiki.vn/search?q={quote_plus(kw)}"
    q = f"{shop_name.strip()} {kw}".strip() if shop_name.strip() and "google" not in shop_name.lower() else kw
    return f"https://www.google.com/search?q={quote_plus(q)}"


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
    for source, (domain, _) in MARKETPLACES.items():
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
    Returns offers from Shopee, TikTok Shop, Lazada, Tiki, and local brands.
    Activates automatically when `SERPER_API_KEY` is configured (2,500 free queries on free tier).
    """

    name = "serper_shopping"
    ENDPOINT = "https://google.serper.dev/shopping"
    ORGANIC_ENDPOINT = "https://google.serper.dev/search"

    def __init__(
        self,
        api_key: str = "",
        timeout_seconds: float = 8.0,
        *,
        key_pool: ApiKeyPool | None = None,
        extractor: AgenticWebExtractor | None = None,
    ):
        self._key_pool = key_pool if key_pool is not None else ApiKeyPool("serper", [api_key])
        self.timeout_seconds = timeout_seconds
        self._http_timeout = min(8.0, timeout_seconds)
        self._extractor = extractor
        self._coolmate_collection: tuple[float, list[dict[str, Any]]] | None = None
        self._coolmate_collection_lock = asyncio.Lock()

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
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title") or "").strip()
            link = unwrap_search_result_url(str(raw.get("link") or "")) or ""
            price = parse_vnd_price(raw.get("price"))
            category = classify_fashion_title(title)
            src = listing_source(link) or (
                _infer_source_from_link_or_shop(link, str(raw.get("source") or ""))
                if _is_google_shopping_offer_link(link)
                else None
            )
            if src is None or (target_source is not None and src != target_source):
                continue
            if price <= 0 or not category or (category_hint and category != category_hint):
                continue

            host = urlsplit(link).hostname or ""
            identity = f"{host}:{urlsplit(link).path.rstrip('/')}"
            ext_id = str(raw.get("productId") or hashlib.sha256(identity.encode()).hexdigest()[:16])
            shop = str(raw.get("source") or host).strip()
            img = public_listing_url(str(raw.get("imageUrl") or raw.get("thumbnail") or ""))
            brand = raw.get("brand")
            if isinstance(brand, dict):
                brand = brand.get("name")
            rating = _parse_rating(raw.get("rating"))
            rating_count = _parse_count(raw.get("ratingCount"))

            out.append(
                Product(
                    id=f"{src.value}:serper-{ext_id}",
                    source=src,
                    external_id=f"serper-{ext_id}",
                    title=title,
                    brand=brand.strip() if isinstance(brand, str) else None,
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
                    rating=rating,
                    rating_count=rating_count,
                    sold_count=0,
                    shop_name=shop,
                    shop_badge=None,
                    url=_resolve_shop_url(link, src, title, shop),
                    images=[str(img)] if img else [],
                    fetched_at=now,
                )
            )
        return out

    async def _request_rows(
        self, client: httpx.AsyncClient, endpoint: str, payload: dict[str, Any], field: str
    ) -> list[dict[str, Any]]:
        last_exc: Exception | None = None
        for key in self._key_pool.iter_candidate_keys():
            try:
                response = await client.post(endpoint, json=payload, headers={"X-API-KEY": key})
                response.raise_for_status()
                rows = response.json().get(field) or []
                self._key_pool.mark_success(key)
                return rows
            except Exception as exc:
                last_exc = exc
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        if last_exc is not None:
            raise last_exc
        return []

    async def fetch_by_keyword(
        self,
        query: str,
        category_hint: str | None = None,
        gender_hint: str | None = None,
        limit: int = 20,
        *,
        target_source: ProductSource | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> list[Product]:
        if not self.is_enabled:
            return []
        payload = {"q": query, "gl": "vn", "hl": "vi", "num": min(limit, 40)}
        async with AsyncExitStack() as stack:
            active_client = client or await stack.enter_async_context(httpx.AsyncClient(timeout=self._http_timeout))
            rows = await self._request_rows(active_client, self.ENDPOINT, payload, "shopping")
        return self.normalize_shopping_results(
            rows, category_hint=category_hint, gender_hint=gender_hint, limit=limit, target_source=target_source
        )

    async def _read_product_pages(
        self,
        links: list[str],
        source: ProductSource,
        intent: ParsedIntent,
    ) -> list[Product]:
        if not self._extractor:
            return []
        product_links = list(dict.fromkeys(links))
        product_links.sort(
            key=lambda url: (
                not matches_garment_scope(
                    intent.raw_query,
                    urlsplit(url).path,
                    intent.category or "",
                )
            )
        )
        offers = await asyncio.gather(
            *(
                asyncio.wait_for(self._extractor.extract_structured_offer(link), timeout=3.5)
                for link in product_links[:6]
            ),
            return_exceptions=True,
        )
        return self.normalize_shopping_results(
            [
                offer
                for offer in offers
                if isinstance(offer, dict) and (source != ProductSource.LOCAL_BRAND or offer.get("imageUrl"))
            ],
            intent.category,
            intent.gender,
            target_source=source,
        )

    async def _organic_offers(
        self,
        client: httpx.AsyncClient,
        query: str,
        source: ProductSource,
        intent: ParsedIntent,
    ) -> list[Product]:
        if not self._extractor:
            return []
        domain = MARKETPLACES.get(source, ("", ""))[0]
        site_filter = (
            "(site:tiktok.com/shop OR site:shop-vn.tiktok.com)"
            if source == ProductSource.TIKTOK_SHOP
            else f"site:{domain}"
            if domain
            else "thời trang cửa hàng sản phẩm"
        )

        async def search_links(terms: str) -> list[str]:
            rows = await self._request_rows(
                client, self.ORGANIC_ENDPOINT, {"q": terms, "gl": "vn", "hl": "vi", "num": 8}, "organic"
            )
            return list(
                dict.fromkeys(
                    link
                    for row in rows
                    if isinstance(row, dict) and (link := unwrap_search_result_url(str(row.get("link") or "")))
                )
            )

        links = await search_links(f"{query} {site_filter}")
        product_links = [link for link in links if listing_source(link) == source]
        if source == ProductSource.LOCAL_BRAND and intent.brand:
            official = next(
                (urlsplit(link).hostname for link in links if brand_evidence(intent.brand, url=link) >= 0.9), None
            )
            if official:
                store_links = [link for link in links if urlsplit(link).hostname == official]
                if all(not urlsplit(link).path.strip("/") for link in store_links):
                    terms = query if intent.category else f"{query} áo quần sản phẩm"
                    try:
                        scoped = await search_links(f"{terms} site:{official}")
                    except httpx.HTTPError:
                        scoped = []
                    store_links = list(
                        dict.fromkeys([link for link in scoped if urlsplit(link).hostname == official] + store_links)
                    )
                direct = [link for link in store_links if listing_source(link) == source]
                if not direct:
                    pages = sorted(store_links, key=lambda url: not urlsplit(url).path.strip("/"))
                    found = await asyncio.gather(
                        *(
                            asyncio.wait_for(self._extractor.extract_store_product_links(link), timeout=2.5)
                            for link in pages[:2]
                        ),
                        return_exceptions=True,
                    )
                    direct = [link for group in found if isinstance(group, list) for link in group]
                product_links = [*direct, *product_links]
        return await self._read_product_pages(product_links, source, intent)

    async def _coolmate_collection_rows(self) -> list[dict[str, Any]]:
        if not self._extractor:
            return []
        async with self._coolmate_collection_lock:
            if self._coolmate_collection and self._coolmate_collection[0] > time.monotonic():
                return self._coolmate_collection[1]
            rows = await self._extractor.extract_coolmate_shorts_collection()
            if rows:
                self._coolmate_collection = (time.monotonic() + 90, rows)
            return rows

    async def search(self, intent: ParsedIntent, limit: int = 20) -> list[Product]:
        if not self.is_enabled:
            return []
        query = build_live_product_query(intent)
        selected = [
            source
            for source in dict.fromkeys(intent.include_sources or list(ProductSource))
            if source not in intent.exclude_sources
        ]
        if not selected:
            return []

        matched: dict[str, list[Product]] = {}

        def eligible(product: Product) -> bool:
            return (
                product.source in selected
                and (intent.price_min is None or product.price >= intent.price_min)
                and (intent.price_max is None or product.price <= intent.price_max)
                and matches_garment_scope(intent.raw_query, product.title, product.category)
                and (
                    not intent.brand
                    or bool(
                        brand_evidence(
                            intent.brand,
                            brand=product.brand or "",
                            title=product.title,
                            shop=product.shop_name,
                            url=product.url,
                        )
                    )
                )
            )

        async def lookup(source: ProductSource, client: httpx.AsyncClient) -> None:
            search_query = f"{query} {MARKETPLACES[source][1]}" if source in MARKETPLACES else query
            shopping_error = None
            try:
                products = await self.fetch_by_keyword(
                    query=search_query,
                    category_hint=intent.category,
                    gender_hint=intent.gender,
                    limit=max(12, min(limit, 40)),
                    target_source=None if source == ProductSource.LOCAL_BRAND else source,
                    client=client,
                )
            except httpx.HTTPError as exc:
                shopping_error = exc
                products = []
            offers = [product for product in products if eligible(product)]
            if not offers and source in MARKETPLACES:
                offers = [p for p in await self._organic_offers(client, query, source, intent) if eligible(p)]
            if not offers and shopping_error is not None:
                raise shopping_error
            matched[source.value] = offers

        async def lookup_storefront(client: httpx.AsyncClient) -> None:
            offers = await self._organic_offers(client, query, ProductSource.LOCAL_BRAND, intent)
            matched["official_search"] = [product for product in offers if eligible(product)]

        async def lookup_coolmate_shorts() -> None:
            rows = await self._coolmate_collection_rows()
            offers = self.normalize_shopping_results(
                rows,
                intent.category,
                intent.gender,
                len(rows),
                target_source=ProductSource.LOCAL_BRAND,
            )
            matched["coolmate_store"] = [product for product in offers if eligible(product)]

        labels = [source.value for source in selected]
        outcomes: list[None | BaseException] = []
        try:
            async with asyncio.timeout(self.timeout_seconds * 0.8):
                async with httpx.AsyncClient(timeout=self._http_timeout) as client:
                    tasks = [lookup(source, client) for source in selected]
                    if intent.brand and ProductSource.LOCAL_BRAND in selected:
                        labels.append("official_search")
                        tasks.append(lookup_storefront(client))
                        # Keep the verified storefront available even if Google returns aggregators first.
                        if brand_key(intent.brand) == "coolmate" and has_shorts_phrase(intent.raw_query):
                            labels.insert(0, "coolmate_store")
                            tasks.insert(0, lookup_coolmate_shorts())
                    outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        except TimeoutError:
            if not any(matched.values()):
                raise
            logger.info("Serper deadline reached; returning completed marketplace offers")

        errors = [result for result in outcomes if isinstance(result, Exception)]
        if errors and not any(matched.values()):
            raise errors[0]
        for label, result in zip(labels, outcomes, strict=False):
            if isinstance(result, Exception):
                logger.warning("Serper Shopping failed for %s (%s)", label, type(result).__name__)

        merged = {product.id: product for label in labels for product in matched.get(label, [])}
        return [p for source in selected for p in [item for item in merged.values() if item.source == source][:limit]]
