"""Nguồn ứng viên sản phẩm cho phối đồ (find_alternatives — Overview §4.1 bước 4).

- FixtureProductSearch: đọc fixtures/products_sample.json (dữ liệu GIẢ để dev, link example.com).
- BPipelineProductSearch: gọi pipeline tìm kiếm & xếp hạng thật của B (ParallelSearchEngine + RankingEngine).
  Đây là ĐIỂM GHÉP CHÍNH B → C trong cùng FastAPI service.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from ..schemas import CandidateProduct, CandidateQuery, Category, Gender

logger = logging.getLogger(__name__)

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "products_sample.json"

_VALID_CATEGORIES: set[str] = {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
_VALID_GENDERS: set[str] = {"male", "female", "unisex"}

_CATEGORY_KEYWORDS_VI: dict[str, str] = {
    "tops": "áo",
    "bottoms": "quần",
    "outerwear": "áo khoác",
    "dresses": "váy đầm",
    "shoes": "giày",
    "bags": "túi",
    "accessories": "phụ kiện",
}


class FixtureProductSearch:
    name = "fixtures"

    def __init__(self, image_url_for: Any = None, path: Path = FIXTURE):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.products = [CandidateProduct.model_validate(p) for p in raw]
        if image_url_for:
            for p in self.products:
                if not p.images:
                    p.images = [image_url_for(p.id)]

    async def search(self, q: CandidateQuery) -> list[CandidateProduct]:
        out = []
        for p in self.products:
            if p.category != q.category or p.id in q.exclude_ids:
                continue
            if q.gender and q.gender != "unisex" and p.gender not in (q.gender, "unisex", None):
                continue
            if q.price_max is not None and p.price > q.price_max:
                continue
            out.append(p)
        # giống B: ưu tiên đúng style rồi tới đánh giá/lượt bán
        out.sort(key=lambda p: (p.attributes.get("style") != q.style, -(p.rating or 0), -(p.sold_count or 0)))
        return out[: q.limit]


class BPipelineProductSearch:
    """Nối trực tiếp vào pipeline tìm kiếm & xếp hạng của B (ParallelSearchEngine + RankingEngine)."""

    name = "b_pipeline"
    _FAST_POOL_TTL_S = 120.0

    def __init__(self, search_engine: Any = None, ranking_engine: Any = None, repo: Any = None) -> None:
        if search_engine is not None and ranking_engine is not None:
            self._search_engine = search_engine
            self._ranking_engine = ranking_engine
            self._repo = repo
        else:
            from app.container import build_container

            b_container = build_container()
            self._search_engine = b_container.search_engine
            self._ranking_engine = b_container.ranking_engine
            self._repo = repo if repo is not None else b_container.repo
        # category -> (expires_monotonic, list[Product]) for sub-15ms Style Studio fast_mode shuffles
        self._fast_pool_cache: dict[str, tuple[float, list[Any]]] = {}

    async def _get_fast_category_pool(self, category: str) -> list[Any]:
        """
        Fetch & cache a diverse slice of catalog products for `category` directly from DB
        (combining top-selling items AND newest local-brand items so modern local brands aren't
        starved by legacy Tiki items with high sold_count) with zero LLM/embedding latency.
        """
        if self._repo is None:
            return []
        now = time.monotonic()
        cached = self._fast_pool_cache.get(category)
        if cached and now < cached[0]:
            return cached[1]
        try:
            sold_rows, newest_rows = await asyncio.gather(
                self._repo.query_structured(category=category, sort_by="sold_desc", limit=90),
                self._repo.query_structured(category=category, sort_by="newest", limit=90),
                return_exceptions=True,
            )
            deduped: dict[str, Any] = {}
            for batch in (newest_rows, sold_rows):
                if isinstance(batch, list):
                    for prod in batch:
                        deduped.setdefault(prod.id, prod)
            pool = list(deduped.values())
            if pool:
                self._fast_pool_cache[category] = (now + self._FAST_POOL_TTL_S, pool)
            return pool
        except Exception:
            return []

    def _to_b_request(self, q: CandidateQuery) -> Any:
        from app.schemas.intent import ParsedIntent

        cat_kw = q.keyword or _CATEGORY_KEYWORDS_VI.get(q.category, q.category)
        # A plain slot can use any title in the category. An editorial plan supplies a specific keyword.
        return ParsedIntent(
            raw_query=cat_kw,
            category=q.category,
            keywords_vi=[q.keyword] if q.keyword else [],
            gender=q.gender,
            color=q.color,
            style=q.style,
            occasion=q.occasion,
            climate=q.climate,
            forbid_multipack=q.forbid_multipack,
            require_studio_ready=q.require_studio_ready,
            price_max=q.price_max,
        )

    def _from_b_card(self, card: Any) -> CandidateProduct:
        from app.connectors.normalizers import infer_color, infer_style, normalize_color, normalize_style

        attrs = dict(card.attributes or {})
        norm_color = normalize_color(attrs.get("color")) or infer_color(card.title)
        norm_style = normalize_style(attrs.get("style")) if attrs.get("style") else infer_style(card.title)
        if norm_color:
            attrs["color"] = norm_color
        attrs["style"] = norm_style

        raw_cat = str(card.category or "tops").lower()
        category: Category = raw_cat if raw_cat in _VALID_CATEGORIES else "tops"  # type: ignore[assignment]

        raw_gender = str(attrs.get("gender") or "").lower()
        gender: Gender | None = raw_gender if raw_gender in _VALID_GENDERS else None  # type: ignore[assignment]

        images = list(card.images or [])
        attrs["gallery_images"] = list(images)
        # Surface ONLY current verified v4 solo cutouts (never legacy v3 rectangular/halo cutouts)
        # or clean packshot URLs first for Style Studio Shuffle
        from ..product_cutout import is_current_cutout_url

        raw_cutout = attrs.get("cutout_url")
        valid_cutout = raw_cutout if is_current_cutout_url(raw_cutout) else None
        if raw_cutout and not valid_cutout:
            attrs.pop("cutout_url", None)
        preferred_img = valid_cutout or attrs.get("studio_clean_image")
        if isinstance(preferred_img, str) and preferred_img.startswith(("http://", "https://")):
            images = [preferred_img, *(u for u in images if u != preferred_img)]

        return CandidateProduct(
            id=card.id,
            source=card.source.value if hasattr(card.source, "value") else str(card.source),
            title=card.title,
            brand=card.brand,
            category=category,
            gender=gender,
            price=int(card.price),
            original_price=card.original_price,
            url=card.url,
            affiliate_url=card.affiliate_url,
            images=images,
            rating=card.rating,
            rating_count=card.rating_count,
            sold_count=card.sold_count,
            attributes=attrs,
        )

    async def _search_styling(self, q: CandidateQuery) -> list[CandidateProduct]:
        # Keep catalog selection fast while preserving differently worded and unisex products.
        # Broader live retrieval is independent of the catalog's Gemini query planner.
        broad = q.styling_tier == 3
        indexed: list[Any] = []
        live: list[Any] = []
        failed_sources: list[str] = []

        async def catalog() -> list[Any]:
            if self._repo is None:
                return []
            keyword = (q.keyword or "").removesuffix(" nam").removesuffix(" nữ")
            if broad:
                return await self._get_fast_category_pool(q.category)
            return await self._repo.search_products(
                query_terms=[keyword] if keyword else [],
                category=q.category,
                price_max=q.price_max,
                limit=100,
            )

        async def connect() -> list[Any]:
            intent = self._to_b_request(q).model_copy(
                update={
                    "gender": None,
                    "occasion": None,
                    "style": None,
                    "climate": None,
                    "forbid_multipack": False,
                    "require_studio_ready": False,
                }
            )
            result = await self._search_engine.search(
                intent,
                use_cache=False,
                limit_per_source=24,
                all_sources=broad,
                strategy="auto" if broad else "db_connectors",
                connector_timeout_cap_seconds=12.0 if broad else 3.0,
            )
            failed_sources.extend(result.failed_sources)
            return result.products

        async def bounded(fetch, seconds: float, label: str) -> list[Any]:
            try:
                return await asyncio.wait_for(fetch(), timeout=seconds)
            except Exception as exc:
                failed_sources.append(f"{label}:{type(exc).__name__}")
                return []

        if broad:
            indexed, live = await asyncio.gather(bounded(catalog, 3, "catalog"), bounded(connect, 15, "live"))
        elif self._repo is None:
            live = await bounded(connect, 6, "connectors")
        else:
            indexed = await bounded(catalog, 3, "catalog")

        products = {product.id: product for product in [*indexed, *live]}
        logger.info(
            "Styling retrieval rid=%s slot=%s tier=%d indexed=%d live=%d failed=%s",
            q.styling_trace_id,
            q.category,
            q.styling_tier,
            len(indexed),
            len(live),
            failed_sources,
        )
        excluded = set(q.exclude_ids)
        return [
            self._from_b_card(product)
            for product in products.values()
            if product.price > 0 and product.currency.upper() == "VND" and product.id not in excluded
        ]

    async def search(self, q: CandidateQuery) -> list[CandidateProduct]:
        if q.styling_theme:
            return await self._search_styling(q)

        from app.connectors.gemini_db import is_placeholder_product, is_unrequested_intimate_or_swim

        from ..product_cutout import is_current_cutout_url

        intent = self._to_b_request(q)
        threshold = 0.25 if (q.keyword and q.fast_mode) else (0.35 if q.keyword else 0.20)

        raw_products: list[Any] = []
        if q.fast_mode and self._repo is not None:
            fast_pool = await self._get_fast_category_pool(q.category)
            if fast_pool:
                raw_products = [
                    p
                    for p in fast_pool
                    if not (getattr(self._repo, "name", "") == "supabase" and is_placeholder_product(p))
                    and not is_unrequested_intimate_or_swim(p.title, intent.raw_query)
                ]

        if not raw_products:
            # In interactive fast_mode Shuffle, NEVER trigger slow 5-8s live-web fallback crawls!
            should_sup = (
                None
                if q.fast_mode
                else (
                    lambda products: len(self._ranking_engine.rank(products, intent, relevance_threshold=threshold)) < 3
                )
            )
            search_res = await self._search_engine.search(
                intent,
                limit_per_source=max(48 if q.fast_mode else 40, q.limit * 3),
                should_supplement=should_sup,
            )
            raw_products = search_res.products

        ranked_cards = self._ranking_engine.rank(raw_products, intent, relevance_threshold=threshold)
        if not ranked_cards and q.fast_mode and q.keyword:
            # If the specific archetype keyword had no exact match in cache, fall back to general category pool
            relaxed_intent = intent.model_copy(
                update={"keywords_vi": [], "raw_query": _CATEGORY_KEYWORDS_VI.get(q.category, q.category)}
            )
            ranked_cards = self._ranking_engine.rank(raw_products, relaxed_intent, relevance_threshold=0.15)

        excluded = set(q.exclude_ids)
        candidates: list[CandidateProduct] = []
        for card in ranked_cards:
            if card.id in excluded:
                continue
            cand = self._from_b_card(card)
            if cand.category != q.category:
                continue
            if q.require_studio_ready and cand.attributes.get("studio_ready") is False:
                continue
            if q.gender and q.gender != "unisex" and cand.gender not in (q.gender, "unisex", None):
                continue
            if q.price_max is not None and cand.price > q.price_max:
                continue
            candidates.append(cand)

        if q.style or q.require_studio_ready:
            candidates.sort(
                key=lambda p: (
                    0 if (q.require_studio_ready and is_current_cutout_url(p.attributes.get("cutout_url"))) else 1,
                    (p.attributes.get("style") != q.style) if q.style else False,
                    -(p.rating or 0.0),
                    -(p.sold_count or 0),
                )
            )
        return candidates[: q.limit]
