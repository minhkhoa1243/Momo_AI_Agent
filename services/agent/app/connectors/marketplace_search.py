from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.connectors.base import BaseConnector
from app.connectors.gemini_db import is_unrequested_intimate_or_swim
from app.connectors.gemini_web_search import (
    _extract_grounding_chunks,
    _extract_json_array_or_object,
    _parse_vnd_price,
    _sanitize_public_http_url,
    verify_or_hydrate_product_image,
)
from app.connectors.marketplace_urls import listing_source, unwrap_search_result_url
from app.connectors.normalizers import (
    classify_fashion_title,
    infer_category,
    infer_color,
    infer_gender,
    infer_material,
    infer_style,
    is_suspicious_image_url,
    normalize_product_images,
)
from app.connectors.search_query import build_live_product_query
from app.providers.api_keys import ApiKeyPool, build_gemini_client, should_retry_aq_in_ai_studio
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource
from app.search_constraints import brand_evidence, matches_garment_scope

logger = logging.getLogger(__name__)

_SHOPEE_HOSTS = ("shopee.vn", "s.shopee.vn", "shp.ee", "vn.shp.ee")
_TIKTOK_HOSTS = ("shop-vn.tiktok.com", "shop.tiktok.com", "tiktok.com", "vt.tiktok.com")
_GROUNDING_REDIRECT_HOST = "vertexaisearch.cloud.google.com"

_SNIPPET_PRICE_RE = re.compile(
    r"(?:₫|đ|vnd|giá(?:\s*chỉ)?[:\s]*)\s*(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?\s*(?:k|tr|triệu))|"
    r"(\d{1,3}(?:[.,]\d{3})+)\s*(?:₫|đ|vnđ|vnd)\b|"
    r"(\d+(?:[.,]\d+)?\s*(?:k|tr|triệu))\b",
    re.IGNORECASE,
)


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    h = (host or "").lower().rstrip(".")
    return any(h == d or h.endswith(f".{d}") for d in domains)


def infer_marketplace_source(
    url: str,
    *,
    grounding_title: str = "",
    shop_name: str = "",
    target_source: ProductSource | None = None,
) -> ProductSource | None:
    """
    Accurately classify Shopee / TikTok Shop URLs across all public Vietnamese link formats
    and Gemini Google Search grounding redirect chunks (`vertexaisearch.cloud.google.com`).
    """
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    path = (parsed.path or "").lower()
    if _host_matches(host, _SHOPEE_HOSTS):
        return ProductSource.SHOPEE
    if _host_matches(host, _TIKTOK_HOSTS):
        if host in {"shop-vn.tiktok.com", "shop.tiktok.com", "vt.tiktok.com"}:
            return ProductSource.TIKTOK_SHOP
        if any(seg in path for seg in ("/shop", "/view/product", "/pdp", "/product")):
            return ProductSource.TIKTOK_SHOP
        if target_source == ProductSource.TIKTOK_SHOP:
            return ProductSource.TIKTOK_SHOP
        return None
    if host == _GROUNDING_REDIRECT_HOST:
        hint = normalize_vi(f"{grounding_title} {shop_name}")
        if "shopee" in hint:
            return ProductSource.SHOPEE
        if "tiktok" in hint:
            return ProductSource.TIKTOK_SHOP
        return target_source
    return None


def build_marketplace_search_url(source: ProductSource, keyword: str) -> str:
    q = quote_plus(keyword.strip() or "thời trang")
    if source == ProductSource.SHOPEE:
        return f"https://shopee.vn/search?keyword={q}"
    if source == ProductSource.TIKTOK_SHOP:
        return f"https://www.tiktok.com/search?q={q}+tiktok+shop"
    return f"https://www.google.com/search?q={q}"


def _extract_price_from_snippet(text: str) -> int:
    if not text:
        return 0
    for m in _SNIPPET_PRICE_RE.finditer(text):
        raw = next((g for g in m.groups() if g), "")
        price = _parse_vnd_price(raw)
        if 15_000 <= price <= 50_000_000:
            return price
    return 0


def _match_marketplace_grounding_chunk(
    title: str,
    shop: str,
    chunks: list[tuple[str, str]],
    target_source: ProductSource,
) -> tuple[str | None, str]:
    """Find best verified grounding chunk for the requested marketplace."""
    if not chunks:
        return None, ""
    title_tokens = set(re.findall(r"[a-z0-9]{3,}", normalize_vi(f"{title} {shop}")))
    source_hint = "shopee" if target_source == ProductSource.SHOPEE else "tiktok"
    best: tuple[str, str] | None = None
    best_score = -1
    for uri, chunk_title in chunks:
        safe_uri = _sanitize_public_http_url(uri)
        if not safe_uri:
            continue
        inferred = infer_marketplace_source(safe_uri, grounding_title=chunk_title, target_source=None)
        domain_match = inferred == target_source or source_hint in normalize_vi(f"{chunk_title} {safe_uri}")
        if not domain_match:
            continue
        chunk_tokens = set(re.findall(r"[a-z0-9]{3,}", normalize_vi(f"{chunk_title} {safe_uri}")))
        overlap = len(title_tokens & chunk_tokens)
        score = overlap * 2 + (3 if inferred == target_source else 0)
        if score > best_score:
            best_score = score
            best = (safe_uri, chunk_title)
    return best if best is not None else (None, "")


class _MarketplaceItem(BaseModel):
    title: str
    price_vnd: int = 0
    original_price_vnd: int | None = None
    brand: str | None = None
    shop_name: str | None = None
    shop_badge: str | None = None
    rating: float | None = None
    sold_count: int = 0
    url: str = ""
    image_url: str | None = None
    category: str | None = None
    color: str | None = None
    gender: str | None = None


class _MarketplaceSearchResponse(BaseModel):
    products: list[_MarketplaceItem] = Field(default_factory=list)


class MarketplacePublicSearchConnector(BaseConnector):
    """
    Non-Affiliate Shopee & TikTok Shop Vietnam product discovery connector.

    Uses strictly sanctioned public search backends (zero affiliate approval, zero CAPTCHA bypass):
    1. Serper.dev Google Organic + Rich-Snippet Search (`SERPER_API_KEY`) scoped to `site:shopee.vn`
       and `site:shop-vn.tiktok.com OR site:tiktok.com/shop`.
    2. Official Google Custom Search JSON API (`GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`) with Schema.org
       pagemap Offer/Product/Image extraction.
    3. Google AI Studio Gemini Search Grounding (`GEMINI_API_KEY`) with dedicated per-marketplace
       prompts and grounding-redirect domain resolution (works out of the box with no extra keys).
    """

    name = "shopee_tiktok_search"
    SERPER_SEARCH_ENDPOINT = "https://google.serper.dev/search"
    GOOGLE_CSE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"

    def __init__(
        self,
        *,
        gemini_api_key: str = "",
        gemini_model: str = "gemini-3.5-flash-lite",
        serper_api_key: str = "",
        google_cse_api_key: str = "",
        google_cse_cx: str = "",
        enabled: bool = True,
        timeout_seconds: float = 8.0,
        gemini_client: Any | None = None,
        gemini_key_pool: ApiKeyPool | None = None,
        serper_key_pool: ApiKeyPool | None = None,
        google_cse_key_pool: ApiKeyPool | None = None,
        gemini_fallback_models: list[str] | None = None,
    ):
        self._gemini_api_key = (gemini_api_key or "").strip()
        self._gemini_pool = (
            gemini_key_pool
            if gemini_key_pool is not None
            else ApiKeyPool("gemini", [self._gemini_api_key] if self._gemini_api_key else [])
        )
        self._gemini_clients_by_key: dict[str, Any] = {}
        self._gemini_model = gemini_model
        self._gemini_fallback_models = list(
            gemini_fallback_models
            if gemini_fallback_models is not None
            else ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
        )
        self._serper_api_key = (serper_api_key or "").strip()
        self._serper_pool = (
            serper_key_pool
            if serper_key_pool is not None
            else ApiKeyPool("serper", [self._serper_api_key] if self._serper_api_key else [])
        )
        self._google_cse_api_key = (google_cse_api_key or "").strip()
        self._google_cse_pool = (
            google_cse_key_pool
            if google_cse_key_pool is not None
            else ApiKeyPool("google_cse", [self._google_cse_api_key] if self._google_cse_api_key else [])
        )
        self._google_cse_cx = (google_cse_cx or "").strip()
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._gemini_client = gemini_client

    @property
    def active_backends(self) -> list[str]:
        backends: list[str] = []
        if self._serper_pool.total_keys > 0:
            backends.append("serper_web")
        if self._google_cse_pool.total_keys > 0 and self._google_cse_cx:
            backends.append("google_cse")
        if self._gemini_pool.total_keys > 0 or self._gemini_client is not None:
            backends.append("gemini_grounding")
        return backends

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and self.active_backends)

    def _gemini_client_for_key(self, key: str) -> Any:
        client = self._gemini_clients_by_key.get(key)
        if client is None:
            client = build_gemini_client(key)
            self._gemini_clients_by_key[key] = client
        return client

    def _get_gemini_client(self) -> Any:
        if self._gemini_client is not None:
            return self._gemini_client
        key = self._gemini_pool.get_active_key(allow_fallback_when_all_cooled=True)
        if not key:
            raise RuntimeError("No Gemini/Google API key configured.")
        return self._gemini_client_for_key(key)

    def _gemini_candidate_models(self) -> list[str]:
        out = [self._gemini_model]
        for m in self._gemini_fallback_models:
            if m and m not in out:
                out.append(m)
        return out

    def _gemini_generate_on_client(self, client: Any, prompt: str, config: Any) -> Any:
        last_404: Exception | None = None
        for idx, cand_model in enumerate(self._gemini_candidate_models()):
            try:
                resp = client.models.generate_content(
                    model=cand_model,
                    contents=prompt,
                    config=config,
                )
                if idx > 0:
                    self._gemini_model = cand_model
                return resp
            except Exception as exc:
                msg = str(exc)
                if "404" in msg or "NOT_FOUND" in msg:
                    last_404 = exc
                    continue
                raise
        assert last_404 is not None
        raise last_404

    def _gemini_generate_with_rotation(self, prompt: str, config: Any) -> Any:
        if self._gemini_client is not None:
            return self._gemini_generate_on_client(self._gemini_client, prompt, config)
        candidates = self._gemini_pool.iter_candidate_keys()
        if not candidates:
            rem = self._gemini_pool.soonest_recovery_seconds()
            raise RuntimeError(
                f"429 RESOURCE_EXHAUSTED: all {self._gemini_pool.total_keys} Google API key(s) in cooldown ({rem}s)"
            )
        last_exc: Exception | None = None
        for key in candidates:
            client = self._gemini_client_for_key(key)
            try:
                resp = self._gemini_generate_on_client(client, prompt, config)
                self._gemini_pool.mark_success(key)
                return resp
            except Exception as exc:
                if should_retry_aq_in_ai_studio(key, exc):
                    try:
                        ai_client = build_gemini_client(key, vertexai=False)
                        resp = self._gemini_generate_on_client(ai_client, prompt, config)
                        self._gemini_clients_by_key[key] = ai_client
                        self._gemini_pool.mark_success(key)
                        return resp
                    except Exception as retry_exc:
                        exc = retry_exc
                last_exc = exc
                rotated, _ = self._gemini_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _target_marketplaces(intent: ParsedIntent) -> list[ProductSource]:
        supported = [ProductSource.SHOPEE, ProductSource.TIKTOK_SHOP]
        if intent.include_sources:
            targets = [s for s in supported if s in intent.include_sources and s not in intent.exclude_sources]
        else:
            targets = [s for s in supported if s not in intent.exclude_sources]
        return targets

    def _build_site_query(self, intent: ParsedIntent, target: ProductSource) -> str:
        kw = build_live_product_query(intent) or intent.raw_query.strip()
        if target == ProductSource.SHOPEE:
            return f"site:shopee.vn {kw}"
        return f"(site:shop-vn.tiktok.com OR site:tiktok.com/shop) {kw}"

    async def _search_serper_web(
        self,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        candidates = self._serper_pool.iter_candidate_keys()
        if not candidates:
            return []
        raw_q = intent.raw_query.strip()
        base_q = raw_q if (raw_q and len(raw_q) <= 64) else (build_live_product_query(intent) or raw_q)
        target_label = "shopee" if target == ProductSource.SHOPEE else "tiktok shop"
        shop_payload = {"q": f"{base_q} {target_label}", "gl": "vn", "hl": "vi", "num": min(max(limit * 3, 15), 40)}
        site_q = self._build_site_query(intent, target)
        web_payload = {"q": site_q, "gl": "vn", "hl": "vi", "num": min(max(limit, 8), 20)}

        from app.connectors.serper_shopping import SerperShoppingConnector

        last_exc: Exception | None = None
        for key in candidates:
            headers = {"X-API-KEY": key, "Content-Type": "application/json"}
            try:
                async with httpx.AsyncClient(timeout=min(self.timeout_seconds, 8.0)) as client:
                    # Prefer Serper /shopping (returns live Shopee/TikTok Shop prices, ratings, review counts & images!)
                    shop_resp = await client.post(SerperShoppingConnector.ENDPOINT, json=shop_payload, headers=headers)
                    shop_resp.raise_for_status()
                    shop_body = shop_resp.json()
                    shop_items = SerperShoppingConnector(api_key=key).normalize_shopping_results(
                        shop_body.get("shopping") or [],
                        category_hint=intent.category,
                        gender_hint=intent.gender,
                        limit=limit,
                        target_source=target,
                    )
                    if intent.price_min is not None:
                        shop_items = [p for p in shop_items if p.price >= intent.price_min]
                    if intent.price_max is not None:
                        shop_items = [p for p in shop_items if p.price <= intent.price_max]
                    if shop_items:
                        self._serper_pool.mark_success(key)
                        return shop_items

                    # Fallback to Serper /search organic site: query
                    resp = await client.post(self.SERPER_SEARCH_ENDPOINT, json=web_payload, headers=headers)
                    resp.raise_for_status()
                    body = resp.json()
                self._serper_pool.mark_success(key)
                return self._normalize_serper_organic(
                    body.get("organic") or [], intent=intent, target=target, limit=limit
                )
            except Exception as exc:
                last_exc = exc
                rotated, _ = self._serper_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        if last_exc is not None:
            raise last_exc
        return []

    def _normalize_serper_organic(
        self,
        rows: list[dict[str, Any]],
        *,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        now = datetime.now(UTC)
        out: list[Product] = []
        seen_urls: set[str] = set()
        for row in rows:
            if len(out) >= limit:
                break
            link = unwrap_search_result_url(str(row.get("link") or ""))
            if not link or link in seen_urls or listing_source(link) != target:
                continue
            raw_title = str(row.get("title") or "").strip()
            title = re.sub(r"\s*[\|\-–]\s*(?:Shopee Việt Nam|Shopee|TikTok Shop).*$", "", raw_title, flags=re.I).strip()
            if len(title) < 4 or is_unrequested_intimate_or_swim(title, intent.raw_query):
                continue

            category = classify_fashion_title(title) or intent.category or infer_category(title, fallback="")
            if not category or (intent.category and category != intent.category):
                continue

            if not matches_garment_scope(intent.raw_query, title, category):
                continue
            if intent.brand and not brand_evidence(intent.brand, title=title, url=link):
                continue
            snippet = str(row.get("snippet") or "")
            price = _parse_vnd_price(row.get("price") or row.get("priceRange")) or _extract_price_from_snippet(
                f"{raw_title} {snippet}"
            )
            if price <= 0:
                continue
            if intent.price_min is not None and price < intent.price_min:
                continue
            if intent.price_max is not None and price > intent.price_max:
                continue

            seen_urls.add(link)
            img = _sanitize_public_http_url(str(row.get("imageUrl") or row.get("thumbnailUrl") or ""))
            images = normalize_product_images([img]) if img and not is_suspicious_image_url(img) else []
            ext_id = f"pub-{hashlib.sha1(link.encode()).hexdigest()[:12]}"
            rating_val = row.get("rating")
            rating_cnt = row.get("ratingCount")
            badge = "Shopee" if target == ProductSource.SHOPEE else "TikTok Shop"
            if "mall" in normalize_vi(f"{raw_title} {snippet}"):
                badge = "Shopee Mall" if target == ProductSource.SHOPEE else "TikTok Mall"

            out.append(
                Product(
                    id=f"{target.value}:{ext_id}",
                    source=target,
                    external_id=ext_id,
                    title=title,
                    brand=intent.brand,
                    category=category,
                    attributes={
                        "gender": infer_gender(title, default=intent.gender or "unisex"),
                        "color": infer_color(title),
                        "material": infer_material(title),
                        "style": infer_style(title, default=intent.style or "casual"),
                        "discovery_source": f"{self.name}:serper_web",
                    },
                    price=price,
                    currency="VND",
                    rating=float(rating_val) if isinstance(rating_val, (int, float)) else None,
                    rating_count=int(rating_cnt or 0) if isinstance(rating_cnt, (int, float)) else 0,
                    sold_count=0,
                    shop_name="Shopee VN" if target == ProductSource.SHOPEE else "TikTok Shop VN",
                    shop_badge=badge,
                    url=link,
                    images=images,
                    semantic_score=0.79,
                    fetched_at=now,
                )
            )
        return out

    async def _search_google_cse(
        self,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        candidates = self._google_cse_pool.iter_candidate_keys()
        if not (candidates and self._google_cse_cx):
            return []
        base_params = {
            "cx": self._google_cse_cx,
            "q": self._build_site_query(intent, target),
            "gl": "vn",
            "hl": "vi",
            "num": min(max(limit, 5), 10),
        }
        last_exc: Exception | None = None
        for key in candidates:
            try:
                async with httpx.AsyncClient(timeout=min(self.timeout_seconds, 6.0)) as client:
                    resp = await client.get(self.GOOGLE_CSE_ENDPOINT, params={"key": key, **base_params})
                    resp.raise_for_status()
                    body = resp.json()
                self._google_cse_pool.mark_success(key)
                return self._normalize_google_cse(body.get("items") or [], intent=intent, target=target, limit=limit)
            except Exception as exc:
                last_exc = exc
                rotated, _ = self._google_cse_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        if last_exc is not None:
            raise last_exc
        return []

    def _normalize_google_cse(
        self,
        rows: list[dict[str, Any]],
        *,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        now = datetime.now(UTC)
        out: list[Product] = []
        seen_urls: set[str] = set()
        for row in rows:
            if len(out) >= limit:
                break
            link = _sanitize_public_http_url(str(row.get("link") or ""))
            if not link or link in seen_urls:
                continue
            if infer_marketplace_source(link, target_source=None) != target:
                continue

            raw_title = str(row.get("title") or "").strip()
            title = re.sub(r"\s*[\|\-–]\s*(?:Shopee Việt Nam|Shopee|TikTok Shop).*$", "", raw_title, flags=re.I).strip()
            if len(title) < 4 or is_unrequested_intimate_or_swim(title, intent.raw_query):
                continue

            category = classify_fashion_title(title) or intent.category or infer_category(title, fallback="")
            if not category or (intent.category and category != intent.category):
                continue

            pagemap = row.get("pagemap") or {}
            offers = pagemap.get("offer") or []
            metatags = pagemap.get("metatags") or []
            cse_imgs = pagemap.get("cse_image") or pagemap.get("cse_thumbnail") or []
            snippet = str(row.get("snippet") or "")

            price = 0
            if offers and isinstance(offers[0], dict):
                price = _parse_vnd_price(offers[0].get("price"))
            if price <= 0 and metatags and isinstance(metatags[0], dict):
                price = _parse_vnd_price(metatags[0].get("product:price:amount"))
            if price <= 0:
                price = _extract_price_from_snippet(f"{raw_title} {snippet}")
            if price <= 0:
                continue
            if intent.price_min is not None and price < intent.price_min:
                continue
            if intent.price_max is not None and price > intent.price_max:
                continue

            images: list[str] = []
            if metatags and isinstance(metatags[0], dict):
                og = _sanitize_public_http_url(str(metatags[0].get("og:image") or ""))
                if og and not is_suspicious_image_url(og):
                    images.append(og)
            if not images and cse_imgs and isinstance(cse_imgs[0], dict):
                ci = _sanitize_public_http_url(str(cse_imgs[0].get("src") or ""))
                if ci and not is_suspicious_image_url(ci):
                    images.append(ci)
            images = normalize_product_images(images)

            seen_urls.add(link)
            ext_id = f"cse-{hashlib.sha1(link.encode()).hexdigest()[:12]}"
            out.append(
                Product(
                    id=f"{target.value}:{ext_id}",
                    source=target,
                    external_id=ext_id,
                    title=title,
                    brand=intent.brand,
                    category=category,
                    attributes={
                        "gender": infer_gender(title, default=intent.gender or "unisex"),
                        "color": infer_color(title),
                        "material": infer_material(title),
                        "style": infer_style(title, default=intent.style or "casual"),
                        "discovery_source": f"{self.name}:google_cse",
                    },
                    price=price,
                    currency="VND",
                    shop_name="Shopee VN" if target == ProductSource.SHOPEE else "TikTok Shop VN",
                    shop_badge="Shopee" if target == ProductSource.SHOPEE else "TikTok Shop",
                    url=link,
                    images=images,
                    semantic_score=0.80,
                    fetched_at=now,
                )
            )
        return out

    def _build_gemini_marketplace_prompt(self, intent: ParsedIntent, target: ProductSource, limit: int) -> str:
        kw = build_live_product_query(intent) or intent.raw_query.strip()
        if target == ProductSource.SHOPEE:
            platform_label = "Shopee Vietnam"
            site_clause = "site:shopee.vn"
            example_urls = "https://shopee.vn/..."
        else:
            platform_label = "TikTok Shop Vietnam"
            site_clause = "site:shop-vn.tiktok.com OR site:tiktok.com/shop"
            example_urls = "https://shop-vn.tiktok.com/view/product/... or https://www.tiktok.com/shop/pdp/..."

        constraints: list[str] = []
        if intent.category:
            constraints.append(f"Category: {intent.category}")
        if intent.gender:
            constraints.append(f"Gender: {intent.gender}")
        if intent.color:
            constraints.append(f"Color: {intent.color}")
        if intent.brand:
            constraints.append(f"Brand: {intent.brand}")
        if intent.price_min is not None or intent.price_max is not None:
            lo = f"{intent.price_min:,}" if intent.price_min else "0"
            hi = f"{intent.price_max:,}" if intent.price_max else "any"
            constraints.append(f"Budget: {lo} - {hi} VND")

        return (
            f"Use Google Search ({site_clause}) to find real fashion products currently listed on {platform_label}.\n"
            f"Search query: {kw}\n"
            f"Original user request: {intent.raw_query}\n"
            f"Constraints: {'; '.join(constraints) or 'None'}\n"
            f"Return up to {min(limit, 8)} real {platform_label} product listings as JSON with key 'products'.\n"
            "For each product include:\n"
            '- "title": exact listing title (without trailing "| Shopee Việt Nam")\n'
            '- "price_vnd": integer price in VND from the search snippet (e.g. 249000)\n'
            '- "original_price_vnd": integer or null\n'
            '- "brand": brand name if shown else null\n'
            '- "shop_name": seller / mall shop name\n'
            '- "shop_badge": e.g. "Shopee Mall", "Shop Yêu Thích", "TikTok Mall", or null\n'
            '- "rating": float 0..5 if shown else null\n'
            '- "sold_count": integer sold count if shown else 0\n'
            f'- "url": exact real product URL from Google Search ({example_urls})\n'
            '- "image_url": null (ONLY set if an exact direct HTTPS image URL appeared verbatim in search results; NEVER guess or fabricate an image URL)\n'
            '- "category": one of tops, bottoms, outerwear, dresses, shoes, bags, accessories\n'
            '- "color": canonical English color\n'
            '- "gender": male, female, or unisex\n'
            "Rules:\n"
            f"- ONLY return listings from {platform_label}.\n"
            "- NEVER invent fake prices or fake URLs; omit any item without a real VND price in search results.\n"
            "- Do NOT return swimwear, bikini, or underwear unless explicitly requested.\n"
            "- Output valid JSON only."
        )

    def _call_gemini_grounded(self, prompt: str) -> Any:
        from google.genai import types

        # Gemini API rejects `response_mime_type="application/json"` when `tools=[GoogleSearch()]` is set (HTTP 400).
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.15,
        )
        return self._gemini_generate_with_rotation(prompt, config)

    def _structure_grounded_text(
        self,
        raw_text: str,
        grounding_chunks: list[tuple[str, str]],
        target: ProductSource,
    ) -> Any:
        """Pass-2 fallback (no tools): convert prose search results into strict JSON schema."""
        from google.genai import types

        platform = "Shopee Vietnam" if target == ProductSource.SHOPEE else "TikTok Shop Vietnam"
        sources_block = "\n".join(f"- {title}: {uri}" for uri, title in grounding_chunks[:12])
        prompt = (
            f"Extract real {platform} fashion products from the search findings below into JSON.\n"
            "Never invent prices or URLs; omit items without a real VND price.\n\n"
            f"FINDINGS:\n{raw_text[:6000]}\n\n"
            f"GROUNDING SOURCES:\n{sources_block or 'None'}"
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_MarketplaceSearchResponse,
            temperature=0.0,
        )
        return self._gemini_generate_with_rotation(prompt, config)

    def _normalize_gemini_response(
        self,
        response: Any,
        *,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        raw_items: list[Any] = []
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, _MarketplaceSearchResponse):
            raw_items = [it.model_dump() for it in parsed.products]
        else:
            text = str(getattr(response, "text", "") or "").strip()
            if not text:
                return []
            payload = _extract_json_array_or_object(text)
            if isinstance(payload, dict) and isinstance(payload.get("products"), list):
                raw_items = payload["products"]
            elif isinstance(payload, list):
                raw_items = payload
            else:
                return []

        grounding_chunks = _extract_grounding_chunks(response)
        now = datetime.now(UTC)
        results: list[Product] = []
        seen_urls: set[str] = set()

        for item in raw_items:
            if len(results) >= limit:
                break
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if len(title) < 4 or is_unrequested_intimate_or_swim(title, intent.raw_query):
                continue

            classified = classify_fashion_title(title)
            raw_cat = str(item.get("category") or "").strip().lower()
            category = classified or (
                raw_cat
                if raw_cat in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
                else infer_category(title, fallback="")
            )
            if not category or (intent.category and category != intent.category):
                continue

            price = _parse_vnd_price(item.get("price_vnd") or item.get("price"))
            if price <= 0:
                continue
            if intent.price_min is not None and price < intent.price_min:
                continue
            if intent.price_max is not None and price > intent.price_max:
                continue

            orig_price = _parse_vnd_price(item.get("original_price_vnd") or item.get("original_price"))
            if orig_price <= price:
                orig_price = None

            shop_name = str(
                item.get("shop_name") or ("Shopee VN" if target == ProductSource.SHOPEE else "TikTok Shop VN")
            ).strip()
            raw_url = str(item.get("url") or "").strip()
            safe_url = _sanitize_public_http_url(raw_url)
            chunk_title = ""
            if safe_url:
                inferred = infer_marketplace_source(safe_url, shop_name=shop_name, target_source=None)
                if inferred != target:
                    safe_url = None
            if not safe_url:
                safe_url, chunk_title = _match_marketplace_grounding_chunk(title, shop_name, grounding_chunks, target)
            if not safe_url:
                # Never fabricate a fake PDP URL — link transparently to the official marketplace search for this exact title
                safe_url = build_marketplace_search_url(target, title)
            if safe_url in seen_urls:
                continue
            seen_urls.add(safe_url)

            inferred_final = infer_marketplace_source(
                safe_url,
                grounding_title=chunk_title,
                shop_name=shop_name,
                target_source=target,
            )
            if inferred_final != target:
                continue

            images: list[str] = []
            safe_img = _sanitize_public_http_url(str(item.get("image_url") or "").strip())
            if safe_img and not is_suspicious_image_url(safe_img):
                images = normalize_product_images([safe_img])

            ext_id = f"mkt-{hashlib.sha1(f'{target.value}:{safe_url}:{title}'.encode()).hexdigest()[:12]}"
            color = infer_color(title, fallback=str(item.get("color") or "").strip() or None)
            gender = str(item.get("gender") or "").strip().lower()
            if gender not in {"male", "female", "unisex"}:
                gender = infer_gender(title, default=intent.gender or "unisex")

            rating_raw = item.get("rating")
            rating = (
                float(rating_raw) if isinstance(rating_raw, (int, float)) and 0.0 <= float(rating_raw) <= 5.0 else None
            )
            sold_raw = item.get("sold_count")
            sold = int(sold_raw) if isinstance(sold_raw, (int, float)) and sold_raw > 0 else 0
            badge = str(item.get("shop_badge") or "").strip() or (
                "Shopee Web" if target == ProductSource.SHOPEE else "TikTok Shop Web"
            )

            results.append(
                Product(
                    id=f"{target.value}:{ext_id}",
                    source=target,
                    external_id=ext_id,
                    title=title,
                    brand=str(item.get("brand") or "").strip() or None,
                    category=category,
                    attributes={
                        "gender": gender,
                        "color": color,
                        "material": infer_material(title),
                        "style": infer_style(title, default=intent.style or "casual"),
                        "discovery_source": f"{self.name}:gemini_grounding",
                    },
                    price=price,
                    original_price=orig_price,
                    rating=rating,
                    sold_count=sold,
                    shop_name=shop_name,
                    shop_badge=badge,
                    url=safe_url,
                    images=images,
                    semantic_score=0.78,
                    fetched_at=now,
                )
            )
        return results

    async def _hydrate_public_og_image(self, product: Product) -> Product:
        """Best-effort public OpenGraph image lookup for imageless direct links (no anti-bot bypass)."""
        if product.images:
            return product
        parsed = urlparse(product.url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if not host or host == _GROUNDING_REDIRECT_HOST or "/search" in parsed.path:
            return product
        try:
            async with httpx.AsyncClient(
                timeout=2.2,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (compatible; MoMoFashionBot/1.0)", "Accept": "text/html"},
            ) as client:
                resp = await client.get(product.url)
                if resp.status_code != 200 or len(resp.content) > 512_000:
                    return product
                soup = BeautifulSoup(resp.text[:80_000], "html.parser")
                for prop in ("og:image", "twitter:image"):
                    tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
                    img = _sanitize_public_http_url(str(tag.get("content") or "")) if tag else None
                    if img:
                        return product.model_copy(update={"images": [img]})
        except Exception:
            return product
        return product

    async def _search_single_marketplace(
        self,
        intent: ParsedIntent,
        target: ProductSource,
        limit: int,
    ) -> list[Product]:
        # Tier 1: Fast structured Serper organic web search (when SERPER_API_KEY/KEYS is configured)
        if self._serper_pool.total_keys > 0:
            try:
                items = await self._search_serper_web(intent, target, limit)
                if items:
                    return items
            except Exception as exc:
                logger.warning("Serper marketplace search failed for %s (%s)", target.value, type(exc).__name__)

        # Tier 2: Official Google Custom Search JSON API (when GOOGLE_CSE_API_KEY/KEYS + CX configured)
        if self._google_cse_pool.total_keys > 0 and self._google_cse_cx:
            try:
                items = await self._search_google_cse(intent, target, limit)
                if items:
                    return items
            except Exception as exc:
                logger.warning("Google CSE search failed for %s (%s)", target.value, type(exc).__name__)

        # Tier 3: Gemini Google Search Grounding (rotates across AI Studio & Vertex Express keys)
        if self._gemini_pool.total_keys > 0 or self._gemini_client is not None:
            prompt = self._build_gemini_marketplace_prompt(intent, target, limit)
            response = await asyncio.wait_for(
                asyncio.to_thread(self._call_gemini_grounded, prompt),
                timeout=self.timeout_seconds,
            )
            items = self._normalize_gemini_response(response, intent=intent, target=target, limit=limit)
            if not items:
                raw_text = str(getattr(response, "text", "") or "").strip()
                chunks = _extract_grounding_chunks(response)
                if raw_text and _extract_json_array_or_object(raw_text) is None:
                    try:
                        structured_resp = await asyncio.wait_for(
                            asyncio.to_thread(self._structure_grounded_text, raw_text, chunks, target),
                            timeout=min(self.timeout_seconds, 5.0),
                        )
                        if not _extract_grounding_chunks(structured_resp) and chunks:
                            orig_cands = getattr(response, "candidates", None)
                            if orig_cands:
                                structured_resp = type(
                                    "_MergedMktResp",
                                    (),
                                    {
                                        "parsed": getattr(structured_resp, "parsed", None),
                                        "text": getattr(structured_resp, "text", ""),
                                        "candidates": orig_cands,
                                    },
                                )()
                        items = self._normalize_gemini_response(
                            structured_resp, intent=intent, target=target, limit=limit
                        )
                    except Exception as exc:
                        logger.debug("Marketplace pass-2 structuring skipped for %s: %s", target.value, exc)
            if items and self._gemini_pool.total_keys > 0:
                hydrated = await asyncio.gather(*(verify_or_hydrate_product_image(p) for p in items[:6]))
                return [*hydrated, *items[6:]]
            if items:
                return items
        return []

    async def search(self, intent: ParsedIntent, limit: int = 10) -> list[Product]:
        if not self.is_enabled or not intent.raw_query.strip():
            return []
        # Never block interactive Style Studio Shuffle with slow live web marketplace lookups
        if intent.require_studio_ready:
            return []

        targets = self._target_marketplaces(intent)
        if not targets:
            return []

        per_target = max(4, limit // len(targets)) if len(targets) > 1 else limit
        outcomes = await asyncio.gather(
            *(self._search_single_marketplace(intent, target, per_target) for target in targets),
            return_exceptions=True,
        )
        results: list[Product] = []
        errors: list[BaseException] = []
        for target, outcome in zip(targets, outcomes, strict=True):
            if isinstance(outcome, BaseException):
                errors.append(outcome)
                logger.warning("Marketplace search failed for %s: %s", target.value, outcome)
                continue
            results.extend(outcome)

        if not results and len(errors) == len(targets):
            raise errors[0]
        return results[:limit]
