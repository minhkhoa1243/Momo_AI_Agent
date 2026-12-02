from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import re
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.connectors.base import BaseConnector
from app.connectors.gemini_db import is_unrequested_intimate_or_swim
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
from app.providers.api_keys import ApiKeyPool, build_gemini_client, should_retry_aq_in_ai_studio
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)


def _sanitize_public_http_url(url: str) -> str | None:
    """Validate an HTTP(S) URL syntactically while rejecting loopback, private IP, and internal hosts."""
    raw = (url or "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "0.0.0.0"} or host.endswith((".local", ".internal", ".localhost")):
        return None
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return None
    except ValueError:
        if "." not in host:
            return None
    return raw


def _infer_source_from_url(url: str, *, grounding_title: str = "", shop_name: str = "") -> ProductSource:
    host = (urlparse(url).hostname or "").lower().rstrip(".")
    for domain, source in (
        ("shopee.vn", ProductSource.SHOPEE),
        ("s.shopee.vn", ProductSource.SHOPEE),
        ("shp.ee", ProductSource.SHOPEE),
        ("lazada.vn", ProductSource.LAZADA),
        ("tiki.vn", ProductSource.TIKI),
        ("shop-vn.tiktok.com", ProductSource.TIKTOK_SHOP),
        ("shop.tiktok.com", ProductSource.TIKTOK_SHOP),
        ("vt.tiktok.com", ProductSource.TIKTOK_SHOP),
        ("tiktok.com", ProductSource.TIKTOK_SHOP),
    ):
        if host == domain or host.endswith(f".{domain}"):
            return source
    if host == "vertexaisearch.cloud.google.com":
        hint = normalize_vi(f"{grounding_title} {shop_name}")
        if "shopee" in hint:
            return ProductSource.SHOPEE
        if "tiktok" in hint:
            return ProductSource.TIKTOK_SHOP
        if "lazada" in hint:
            return ProductSource.LAZADA
        if "tiki" in hint:
            return ProductSource.TIKI
    return ProductSource.LOCAL_BRAND


def _parse_vnd_price(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        price = int(round(value))
        return price if price > 0 else 0
    if not isinstance(value, str):
        return 0
    raw = value.strip().lower()
    if not raw:
        return 0
    # Handle shorthand like "299k", "1.5tr", "1tr2"
    m_tr = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:tr|triệu|trieu)\s*(\d+)?", raw)
    if m_tr:
        base = float(m_tr.group(1).replace(",", "."))
        extra = m_tr.group(2)
        if extra:
            base += float(f"0.{extra}")
        return int(round(base * 1_000_000))
    m_k = re.search(r"(\d+(?:[.,]\d+)?)\s*k\b", raw)
    if m_k:
        return int(round(float(m_k.group(1).replace(",", ".")) * 1_000))
    digits = re.sub(r"[^\d]", "", raw)
    if not digits:
        return 0
    val = int(digits)
    # Guard against bare shorthand like "299" meaning 299k VND
    if 10 <= val <= 999:
        return val * 1_000
    return val


def _extract_json_array_or_object(text: str) -> Any:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    for start_ch, end_ch in (("[", "]"), ("{", "}")):
        start = cleaned.find(start_ch)
        end = cleaned.rfind(end_ch)
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except Exception:
                continue
    try:
        return json.loads(cleaned)
    except Exception:
        return None


def _extract_grounding_chunks(response: Any) -> list[tuple[str, str]]:
    """Extract verified (url, title) pairs from Gemini Google Search grounding metadata."""
    chunks: list[tuple[str, str]] = []
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        meta = getattr(cand, "grounding_metadata", None)
        if meta is None:
            continue
        for chunk in getattr(meta, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            if web is None:
                continue
            uri = str(getattr(web, "uri", "") or "").strip()
            title = str(getattr(web, "title", "") or "").strip()
            if uri:
                chunks.append((uri, title))
    return chunks


def _match_grounding_chunk(title: str, shop: str, chunks: list[tuple[str, str]]) -> tuple[str | None, str]:
    """Fallback to a verified grounding (url, title) when an item's URL is missing or invalid."""
    if not chunks:
        return None, ""
    title_tokens = set(re.findall(r"[a-z0-9]{3,}", normalize_vi(f"{title} {shop}")))
    best_url: str | None = None
    best_title = ""
    best_score = 0
    for uri, chunk_title in chunks:
        safe_uri = _sanitize_public_http_url(uri)
        if not safe_uri:
            continue
        chunk_tokens = set(re.findall(r"[a-z0-9]{3,}", normalize_vi(f"{chunk_title} {safe_uri}")))
        overlap = len(title_tokens & chunk_tokens)
        if overlap > best_score:
            best_score = overlap
            best_url = safe_uri
            best_title = chunk_title
    return best_url, best_title


def _match_grounding_url(title: str, shop: str, chunks: list[tuple[str, str]]) -> str | None:
    return _match_grounding_chunk(title, shop, chunks)[0]


class _WebSearchItem(BaseModel):
    title: str
    price_vnd: int = 0
    original_price_vnd: int | None = None
    brand: str | None = None
    shop_name: str | None = None
    shop_badge: str | None = None
    rating: float | None = None
    rating_count: int = 0
    sold_count: int = 0
    review_highlights: list[str] = Field(default_factory=list)
    url: str = ""
    image_url: str | None = None
    category: str | None = None
    color: str | None = None
    gender: str | None = None


class _WebSearchResponse(BaseModel):
    products: list[_WebSearchItem] = Field(default_factory=list)


class GeminiWebSearchConnector(BaseConnector):
    """
    Live web fashion product search connector using Gemini API with Google Search Grounding
    (`types.Tool(google_search=types.GoogleSearch())`) combined with Structured Outputs.

    Searches real Vietnamese & global fashion retailers directly on the web when the indexed
    database has sparse matches or cannot satisfy descriptive/multi-item queries.
    """

    name = "gemini_web_search"

    def __init__(
        self,
        api_key: str = "",
        model: str = "gemini-3.5-flash-lite",
        enabled: bool = True,
        timeout_seconds: float = 8.0,
        client: Any | None = None,
        *,
        key_pool: ApiKeyPool | None = None,
        fallback_models: list[str] | None = None,
    ):
        self._api_key = (api_key or "").strip()
        self._key_pool = (
            key_pool
            if key_pool is not None
            else ApiKeyPool("gemini", [self._api_key] if self._api_key else [])
        )
        self._clients_by_key: dict[str, Any] = {}
        self._model = model
        self._fallback_models = list(
            fallback_models if fallback_models is not None else ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
        )
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._client = client
        self.last_error: str | None = None

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and (self._key_pool.total_keys > 0 or self._client is not None))

    def _client_for_key(self, key: str) -> Any:
        client = self._clients_by_key.get(key)
        if client is None:
            client = build_gemini_client(key)
            self._clients_by_key[key] = client
        return client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        key = self._key_pool.get_active_key(allow_fallback_when_all_cooled=True)
        if not key:
            raise RuntimeError("No Gemini/Google API key configured for web search.")
        return self._client_for_key(key)

    def _candidate_models(self) -> list[str]:
        out = [self._model]
        for m in self._fallback_models:
            if m and m not in out:
                out.append(m)
        return out

    def _generate_on_client(self, client: Any, contents: Any, config: Any) -> Any:
        last_404: Exception | None = None
        for idx, cand_model in enumerate(self._candidate_models()):
            try:
                resp = client.models.generate_content(
                    model=cand_model,
                    contents=contents,
                    config=config,
                )
                if idx > 0:
                    self._model = cand_model
                return resp
            except Exception as exc:
                msg = str(exc)
                if "404" in msg or "NOT_FOUND" in msg:
                    last_404 = exc
                    continue
                raise
        assert last_404 is not None
        raise last_404

    def _generate_with_rotation(self, contents: Any, config: Any) -> Any:
        if self._client is not None:
            return self._generate_on_client(self._client, contents, config)
        candidates = self._key_pool.iter_candidate_keys()
        if not candidates:
            rem = self._key_pool.soonest_recovery_seconds()
            raise RuntimeError(
                f"429 RESOURCE_EXHAUSTED: all {self._key_pool.total_keys} Google API key(s) in cooldown ({rem}s)"
            )
        last_exc: Exception | None = None
        for key in candidates:
            client = self._client_for_key(key)
            try:
                resp = self._generate_on_client(client, contents, config)
                self._key_pool.mark_success(key)
                return resp
            except Exception as exc:
                if should_retry_aq_in_ai_studio(key, exc):
                    try:
                        ai_client = build_gemini_client(key, vertexai=False)
                        self._clients_by_key[key] = ai_client
                        resp = self._generate_on_client(ai_client, contents, config)
                        self._key_pool.mark_success(key)
                        return resp
                    except Exception as retry_exc:
                        exc = retry_exc
                last_exc = exc
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        assert last_exc is not None
        raise last_exc

    def _build_prompt(self, intent: ParsedIntent, limit: int) -> str:
        constraints: list[str] = []
        if intent.category:
            constraints.append(f"Category: {intent.category}")
        if intent.gender:
            constraints.append(f"Gender: {intent.gender}")
        if intent.color:
            constraints.append(f"Color: {intent.color}")
        if intent.brand:
            constraints.append(f"Brand: {intent.brand}")
        official_domain = {"adidas": "adidas.com.vn", "fnos": "fnos.vn", "rvb": "rvb.vn"}.get(
            normalize_vi(intent.brand or "")
        )
        source_targets = [
            target
            for source, target in (
                (
                    ProductSource.LOCAL_BRAND,
                    f"the official store (site:{official_domain})"
                    if official_domain
                    else "the brand's official Vietnamese website and Vietnamese retailers",
                ),
                (ProductSource.SHOPEE, "Shopee (site:shopee.vn)"),
                (ProductSource.LAZADA, "Lazada (site:lazada.vn)"),
                (ProductSource.TIKI, "Tiki (site:tiki.vn)"),
                (ProductSource.TIKTOK_SHOP, "TikTok Shop (site:tiktok.com/shop)"),
            )
            if source not in intent.exclude_sources and (not intent.include_sources or source in intent.include_sources)
        ]
        if intent.price_min is not None or intent.price_max is not None:
            lo = f"{intent.price_min:,}" if intent.price_min else "0"
            hi = f"{intent.price_max:,}" if intent.price_max else "any"
            constraints.append(f"Budget: {lo} - {hi} VND")
        if intent.exclude_sources:
            constraints.append(f"Exclude marketplaces: {', '.join(s.value for s in intent.exclude_sources)}")

        constraint_block = "\n".join(constraints) or "None"
        return (
            "Search the live web using Google Search for real fashion clothing/footwear/accessory products "
            "available to buy in Vietnam (e.g. Coolmate, Yody, Routine, Canifa, Uniqlo VN, Degrey, DirtyCoins, "
            "Tiki, Lazada, Shopee, or reputable Vietnamese local brands).\n"
            f"User request: {intent.raw_query}\n"
            f"Constraints:\n{constraint_block}\n"
            f"Look for the same item or requested brand on each of these sources: {', '.join(source_targets)}. "
            "Return a relevant offer from as many different sources as possible before adding more from a single source. "
            "A brand mention in a description, a replacement, or an unrelated accessory does not match.\n"
            f"Return up to {min(limit, 10)} real products as a JSON object with key 'products'.\n"
            "Each item MUST have:\n"
            '- "title": exact product name\n'
            '- "price_vnd": integer price in VND (e.g. 299000)\n'
            '- "original_price_vnd": integer or null\n'
            '- "brand": brand name\n'
            '- "shop_name": store/website name\n'
            '- "shop_badge": official/mall badge if shown in search results (e.g. "Shopee Mall", "TikTok Mall", "LazMall", "Tiki Trading"), else null\n'
            '- "rating": float 0..5 ONLY if explicitly shown in search results, else null\n'
            '- "rating_count": integer review count ONLY if shown, else 0\n'
            '- "sold_count": integer sold count ONLY if shown, else 0\n'
            '- "review_highlights": array of up to 2 short factual buyer review/rating snippets observed in search results (e.g. "4.9/5 from 320 reviews, praised for thick fabric"), or [] if none observed\n'
            '- "url": exact real product page URL from your search results\n'
            '- "image_url": null (ONLY set if an exact direct HTTPS product image URL appeared verbatim in search results; NEVER guess or fabricate an image URL)\n'
            '- "category": one of tops, bottoms, outerwear, dresses, shoes, bags, accessories\n'
            '- "color": primary color\n'
            '- "gender": male, female, or unisex\n'
            "Rules:\n"
            "- Only return real fashion items that directly match the user's request.\n"
            "- Spread results across DIFFERENT platforms (Shopee, TikTok Shop, Lazada, Tiki, and official Vietnamese brand stores) whenever real listings exist.\n"
            "- Do NOT return swimwear, bikini, or underwear unless explicitly requested.\n"
            "- Do NOT invent URLs, prices, ratings, or reviews; every fact must come from your Google Search results.\n"
            "- Output valid JSON only."
        )

    def _call_gemini_grounded_search(self, prompt: str) -> Any:
        from google.genai import types

        # Gemini API rejects combining `tools=[GoogleSearch()]` with `response_mime_type="application/json"`
        # (HTTP 400 INVALID_ARGUMENT). Request grounded JSON in text, then structure via pass-2 only if needed.
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
        )
        return self._generate_with_rotation(prompt, config)

    def _structure_grounded_text(self, raw_text: str, grounding_chunks: list[tuple[str, str]]) -> Any:
        """Pass-2 fallback (no tools): convert markdown/prose search results into strict JSON schema."""
        from google.genai import types

        sources_block = "\n".join(f"- {title}: {uri}" for uri, title in grounding_chunks[:12])
        prompt = (
            "Convert the grounded fashion search findings below into the requested JSON schema.\n"
            "Only include real products mentioned in the findings. Never invent prices or URLs.\n\n"
            f"FINDINGS:\n{raw_text[:6000]}\n\n"
            f"VERIFIED GROUNDING SOURCES:\n{sources_block or 'None'}"
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_WebSearchResponse,
            temperature=0.0,
        )
        return self._generate_with_rotation(prompt, config)

    def _normalize_response(
        self,
        response: Any,
        intent: ParsedIntent,
        limit: int,
    ) -> list[Product]:
        raw_items: list[Any] = []
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, _WebSearchResponse):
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
        results: list[Product] = []
        seen_urls: set[str] = set()

        for item in raw_items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if len(title) < 4:
                continue
            if is_unrequested_intimate_or_swim(title, intent.raw_query):
                continue

            # Ensure the item is genuinely fashion-related.
            classified = classify_fashion_title(title)
            raw_cat = str(item.get("category") or "").strip().lower()
            category = classified or (
                raw_cat
                if raw_cat in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
                else infer_category(title, fallback="")
            )
            if not category:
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

            shop_name = str(item.get("shop_name") or item.get("brand") or "Web Store").strip()
            brand = str(item.get("brand") or "").strip() or None

            raw_url = str(item.get("url") or "").strip()
            safe_url = _sanitize_public_http_url(raw_url)
            matched_chunk_title = ""
            if not safe_url:
                safe_url, matched_chunk_title = _match_grounding_chunk(title, shop_name, grounding_chunks)
            if not safe_url or safe_url in seen_urls:
                continue
            seen_urls.add(safe_url)

            source = _infer_source_from_url(safe_url, grounding_title=matched_chunk_title, shop_name=shop_name)
            if intent.include_sources and source not in intent.include_sources:
                continue
            if intent.exclude_sources and source in intent.exclude_sources:
                continue

            images: list[str] = []
            safe_img = _sanitize_public_http_url(str(item.get("image_url") or "").strip())
            if safe_img and not is_suspicious_image_url(safe_img):
                images = normalize_product_images([safe_img])

            ext_id = "gweb-" + hashlib.sha1(f"{safe_url}:{title}".encode()).hexdigest()[:12]
            color = infer_color(title, fallback=str(item.get("color") or "").strip() or None)
            gender = str(item.get("gender") or "").strip().lower()
            if gender not in {"male", "female", "unisex"}:
                gender = infer_gender(title, default=intent.gender or "unisex")

            rating_raw = item.get("rating")
            rating = (
                round(float(rating_raw), 2)
                if isinstance(rating_raw, (int, float)) and 0.0 < float(rating_raw) <= 5.0
                else None
            )
            rating_cnt_raw = item.get("rating_count")
            rating_count = int(rating_cnt_raw) if isinstance(rating_cnt_raw, (int, float)) and rating_cnt_raw > 0 else 0
            sold_raw = item.get("sold_count")
            sold_count = int(sold_raw) if isinstance(sold_raw, (int, float)) and sold_raw > 0 else 0
            raw_hl = item.get("review_highlights")
            review_highlights = (
                [str(x).strip()[:160] for x in raw_hl if str(x).strip()][:3]
                if isinstance(raw_hl, list)
                else []
            )
            shop_badge = str(item.get("shop_badge") or "").strip() or ("Web Verified" if grounding_chunks else None)

            results.append(
                Product(
                    id=f"{source.value}:{ext_id}",
                    source=source,
                    external_id=ext_id,
                    title=title,
                    brand=brand,
                    category=category,
                    attributes={
                        "gender": gender,
                        "color": color,
                        "material": infer_material(title),
                        "style": infer_style(title, default=intent.style or "casual"),
                        "discovery_source": self.name,
                        **({"review_highlights": review_highlights} if review_highlights else {}),
                    },
                    price=price,
                    original_price=orig_price,
                    rating=rating,
                    rating_count=rating_count,
                    sold_count=sold_count,
                    shop_name=shop_name,
                    shop_badge=shop_badge,
                    url=safe_url,
                    images=images,
                    semantic_score=0.78,
                )
            )
            if len(results) >= limit:
                break

        return results

    async def search(self, intent: ParsedIntent, limit: int = 10) -> list[Product]:
        if not self.is_enabled or not intent.raw_query.strip():
            return []

        prompt = self._build_prompt(intent, limit=limit)
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(self._call_gemini_grounded_search, prompt),
                timeout=self.timeout_seconds,
            )
        except TimeoutError:
            raise
        except Exception as exc:
            self.last_error = str(exc)[:240]
            logger.warning("GeminiWebSearchConnector failed: %s", self.last_error)
            status = getattr(exc, "code", None)
            raise RuntimeError(
                f"Google Search request failed (HTTP {status})"
                if isinstance(status, int)
                else "Google Search request failed"
            ) from None

        products = self._normalize_response(response, intent=intent, limit=limit)
        if not products:
            raw_text = str(getattr(response, "text", "") or "").strip()
            chunks = _extract_grounding_chunks(response)
            if raw_text and _extract_json_array_or_object(raw_text) is None:
                try:
                    structured_resp = await asyncio.wait_for(
                        asyncio.to_thread(self._structure_grounded_text, raw_text, chunks),
                        timeout=min(self.timeout_seconds, 5.0),
                    )
                    # Reuse original grounding chunks when normalizing pass-2 structured output
                    if not _extract_grounding_chunks(structured_resp) and chunks:
                        orig_cands = getattr(response, "candidates", None)
                        if orig_cands:
                            structured_resp = type(
                                "_MergedResp",
                                (),
                                {
                                    "parsed": getattr(structured_resp, "parsed", None),
                                    "text": getattr(structured_resp, "text", ""),
                                    "candidates": orig_cands,
                                },
                            )()
                    products = self._normalize_response(structured_resp, intent=intent, limit=limit)
                except Exception as exc:
                    logger.debug("GeminiWebSearchConnector pass-2 structuring skipped: %s", exc)
        if products and self._api_key:
            hydrated = await asyncio.gather(*(verify_or_hydrate_product_image(p) for p in products[:6]))
            products = [*hydrated, *products[6:]]
        return products


async def verify_or_hydrate_product_image(product: Product, *, timeout: float = 2.0) -> Product:
    """
    Verify LLM-supplied image URLs actually return a real image (preventing hallucinated/404 pictures)
    and best-effort hydrate public OpenGraph `og:image` from verified product URLs (zero anti-bot bypass).
    """
    import httpx
    from bs4 import BeautifulSoup

    host = (urlparse(product.url).hostname or "").lower().rstrip(".")
    if host.endswith((".test", ".example", ".invalid")):
        return product

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; MoMoFashionBot/1.0)",
        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
    }
    valid_imgs: list[str] = []
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
        for img in product.images[:2]:
            if is_suspicious_image_url(img):
                continue
            img_host = (urlparse(img).hostname or "").lower().rstrip(".")
            if img_host.endswith((".test", ".example", ".invalid")):
                valid_imgs.append(img)
                continue
            try:
                resp = await client.head(img)
                if resp.status_code == 405:
                    resp = await client.get(img, headers={**headers, "Range": "bytes=0-1023"})
                ct = (resp.headers.get("content-type") or "").lower()
                cl_raw = resp.headers.get("content-length")
                cl = int(cl_raw) if cl_raw and cl_raw.isdigit() else None
                if resp.status_code in (200, 206) and ct.startswith("image/") and "svg" not in ct:
                    if cl is None or cl >= 1500:
                        valid_imgs.append(img)
                        break
            except Exception:
                continue

        if valid_imgs:
            return product.model_copy(update={"images": normalize_product_images(valid_imgs)})

        # Strip unverified/broken LLM-guessed image and try public og:image from verified PDP URL
        parsed = urlparse(product.url)
        if not host or host == "vertexaisearch.cloud.google.com" or "/search" in parsed.path:
            return product.model_copy(update={"images": []})
        try:
            resp = await client.get(product.url, headers={"User-Agent": headers["User-Agent"], "Accept": "text/html"})
            if resp.status_code == 200 and len(resp.content) <= 512_000:
                soup = BeautifulSoup(resp.text[:80_000], "html.parser")
                for prop in ("og:image", "twitter:image"):
                    tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
                    og = _sanitize_public_http_url(str(tag.get("content") or "")) if tag else None
                    if og and not is_suspicious_image_url(og):
                        return product.model_copy(update={"images": normalize_product_images([og])})
        except Exception:
            pass
    return product.model_copy(update={"images": []})
