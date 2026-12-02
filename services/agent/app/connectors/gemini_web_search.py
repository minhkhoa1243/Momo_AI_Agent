from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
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
)
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource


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


def _infer_source_from_url(url: str) -> ProductSource:
    host = (urlparse(url).hostname or "").rstrip(".")
    for domain, source in (
        ("shopee.vn", ProductSource.SHOPEE),
        ("lazada.vn", ProductSource.LAZADA),
        ("tiki.vn", ProductSource.TIKI),
        ("tiktok.com", ProductSource.TIKTOK_SHOP),
    ):
        if host == domain or host.endswith(f".{domain}"):
            return source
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


def _match_grounding_url(title: str, shop: str, chunks: list[tuple[str, str]]) -> str | None:
    """Fallback to a verified grounding URL when an item's URL is missing or invalid."""
    if not chunks:
        return None
    title_tokens = set(re.findall(r"[a-z0-9]{3,}", normalize_vi(f"{title} {shop}")))
    best_url: str | None = None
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
    return best_url


class _WebSearchItem(BaseModel):
    title: str
    price_vnd: int = 0
    original_price_vnd: int | None = None
    brand: str | None = None
    shop_name: str | None = None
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
    ):
        self._api_key = (api_key or "").strip()
        self._model = model
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._client = client
        self.last_error: str | None = None

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and (self._api_key or self._client is not None))

    def _get_client(self) -> Any:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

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
            '- "url": exact real product page URL from your search results\n'
            '- "image_url": direct HTTPS product image URL if found in search results, else null\n'
            '- "category": one of tops, bottoms, outerwear, dresses, shoes, bags, accessories\n'
            '- "color": primary color\n'
            '- "gender": male, female, or unisex\n'
            "Rules:\n"
            "- Only return real fashion items that directly match the user's request.\n"
            "- Do NOT return swimwear, bikini, or underwear unless explicitly requested.\n"
            "- Do NOT invent URLs; every URL must come from your Google Search results.\n"
            "- Output valid JSON only."
        )

    def _call_gemini_grounded_search(self, prompt: str) -> Any:
        from google.genai import types

        client = self._get_client()
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            response_mime_type="application/json",
            response_schema=_WebSearchResponse,
            temperature=0.2,
        )
        try:
            return client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=config,
            )
        except Exception as exc:
            msg = str(exc)
            if ("404" in msg or "NOT_FOUND" in msg) and self._model != "gemini-3.5-flash-lite":
                resp = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=prompt,
                    config=config,
                )
                self._model = "gemini-3.5-flash-lite"
                return resp
            raise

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
            if not safe_url:
                safe_url = _match_grounding_url(title, shop_name, grounding_chunks)
            if not safe_url or safe_url in seen_urls:
                continue
            seen_urls.add(safe_url)

            source = _infer_source_from_url(safe_url)
            if intent.include_sources and source not in intent.include_sources:
                continue
            if intent.exclude_sources and source in intent.exclude_sources:
                continue

            images: list[str] = []
            safe_img = _sanitize_public_http_url(str(item.get("image_url") or "").strip())
            if safe_img:
                images.append(safe_img)

            ext_id = "gweb-" + hashlib.sha1(f"{safe_url}:{title}".encode()).hexdigest()[:12]
            color = infer_color(title, fallback=str(item.get("color") or "").strip() or None)
            gender = str(item.get("gender") or "").strip().lower()
            if gender not in {"male", "female", "unisex"}:
                gender = infer_gender(title, default=intent.gender or "unisex")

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
                    },
                    price=price,
                    original_price=orig_price,
                    shop_name=shop_name,
                    shop_badge="Web Verified" if grounding_chunks else None,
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
            status = getattr(exc, "code", None)
            raise RuntimeError(
                f"Google Search request failed (HTTP {status})"
                if isinstance(status, int)
                else "Google Search request failed"
            ) from None

        return self._normalize_response(response, intent=intent, limit=limit)
