from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.connectors.base import BaseConnector
from app.providers.cache import CacheProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product

logger = logging.getLogger(__name__)


@dataclass
class ParallelSearchResult:
    products: list[Product] = field(default_factory=list)
    failed_sources: list[str] = field(default_factory=list)
    cache_hit: bool = False
    connector_stats: list[dict[str, Any]] = field(default_factory=list)


class ParallelSearchEngine:
    """
    B7: Queries all enabled connectors concurrently with strict per-source timeout (5s).
    A single failing or slow marketplace never blocks results from the remaining sources.
    """

    def __init__(
        self,
        connectors: list[BaseConnector],
        cache: CacheProvider,
        timeout_seconds: float = 5.0,
        cache_ttl_seconds: int = 300,
        fallback_connectors: list[BaseConnector] | None = None,
    ):
        self._connectors = connectors
        self._fallback_connectors = list(fallback_connectors or [])
        self._cache = cache
        self._timeout = timeout_seconds
        self._cache_ttl = cache_ttl_seconds

    @staticmethod
    def _cache_key(
        intent: ParsedIntent, limit_per_source: int, supplement_sparse: bool, all_sources: bool = False
    ) -> str:
        key_payload = {
            "query": intent.raw_query,
            "refinement": intent.is_refinement,
            "material": intent.material,
            "limit": limit_per_source,
            "supplement_sparse": supplement_sparse,
            "all_sources": all_sources,
            "category": intent.category,
            "keywords_vi": intent.keywords_vi,
            "keywords_en": intent.keywords_en,
            "brand": intent.brand,
            "gender": intent.gender,
            "color": intent.color,
            "style": intent.style,
            "occasion": intent.occasion,
            "climate": intent.climate,
            "exclude_subcategories": intent.exclude_subcategories,
            "forbid_multipack": intent.forbid_multipack,
            "require_studio_ready": intent.require_studio_ready,
            "price_min": intent.price_min,
            "price_max": intent.price_max,
            "include_sources": [s.value for s in intent.include_sources],
            "exclude_sources": [s.value for s in intent.exclude_sources],
        }
        digest = hashlib.sha256(json.dumps(key_payload, sort_keys=True).encode("utf-8")).hexdigest()[:20]
        return f"momo:search:v3:{digest}"

    async def _run_connector(
        self, connector: BaseConnector, intent: ParsedIntent, limit: int
    ) -> tuple[str, list[Product] | None, dict[str, Any]]:
        timeout = max(self._timeout, float(getattr(connector, "timeout_seconds", self._timeout)))
        t0 = time.perf_counter()
        try:
            items = await asyncio.wait_for(connector.search(intent, limit=limit), timeout=timeout)
            ms = int((time.perf_counter() - t0) * 1000)
            return (
                connector.name,
                items,
                {"connector": connector.name, "status": "ok", "raw_count": len(items), "latency_ms": ms, "error": None},
            )
        except TimeoutError:
            ms = int((time.perf_counter() - t0) * 1000)
            err = f"TimeoutError after {timeout:.1f}s"
            logger.warning("Connector '%s' timed out after %.1fs", connector.name, timeout)
            return (
                connector.name,
                None,
                {"connector": connector.name, "status": "timeout", "raw_count": 0, "latency_ms": ms, "error": err},
            )
        except Exception as exc:
            ms = int((time.perf_counter() - t0) * 1000)
            err = f"{type(exc).__name__}: {str(exc)[:220]}"
            logger.warning("Connector '%s' failed: %s", connector.name, err)
            return (
                connector.name,
                None,
                {"connector": connector.name, "status": "error", "raw_count": 0, "latency_ms": ms, "error": err},
            )

    @staticmethod
    def _is_placeholder_only(products: list[Product]) -> bool:
        if not products:
            return True
        return all(not p.images or all("placehold.co" in str(img) for img in p.images) for p in products)

    async def search(
        self,
        intent: ParsedIntent,
        limit_per_source: int = 60,
        use_cache: bool = True,
        *,
        should_supplement: Callable[[list[Product]], bool] | None = None,
        all_sources: bool = False,
    ) -> ParallelSearchResult:
        cache_key = self._cache_key(intent, limit_per_source, should_supplement is not None, all_sources)
        if use_cache:
            cached = await self._cache.get_json(cache_key)
            if cached is not None:
                return ParallelSearchResult(
                    products=[Product.model_validate(p) for p in cached.get("products", [])],
                    failed_sources=cached.get("failed_sources", []),
                    cache_hit=True,
                    connector_stats=cached.get("connector_stats", []),
                )

        def applicable(connector: BaseConnector) -> bool:
            return connector.is_enabled and (
                connector.source is None
                or (
                    connector.source not in intent.exclude_sources
                    and (not intent.include_sources or connector.source in intent.include_sources)
                )
            )

        active = [c for c in self._connectors if applicable(c)]
        if intent.require_studio_ready and not all_sources:
            catalog_only = [c for c in active if c.name in {"gemini_db", "indexed_catalog"}]
            if catalog_only:
                active = catalog_only
        active_names = {c.name for c in active}
        extra = [c for c in self._fallback_connectors if applicable(c) and c.name not in active_names]
        wants_non_affiliate_marketplace = (
            any(s.value in {"shopee", "tiktok_shop"} for s in intent.include_sources)
            and not intent.require_studio_ready
        )
        if wants_non_affiliate_marketplace:
            promoted = [c for c in extra if c.name == "shopee_tiktok_search"]
            if promoted:
                active.extend(promoted)
                extra = [c for c in extra if c.name != "shopee_tiktok_search"]
        if all_sources:
            active.extend(extra)
            extra = []
        tasks = [self._run_connector(c, intent, limit_per_source) for c in active]
        outcomes = await asyncio.gather(*tasks)

        deduped: dict[str, Product] = {}
        failed_sources: list[str] = []
        connector_stats: list[dict[str, Any]] = []
        for name, items, stat in outcomes:
            connector_stats.append(stat)
            if items is None:
                failed_sources.append(name)
                continue
            for p in items:
                if p.id not in deduped or name in {
                    "tiki_live",
                    "shopee_tiktok_search",
                    "gemini_web_search",
                    "local_brand_json",
                }:
                    deduped[p.id] = p

        if extra:
            primary_products = list(deduped.values())
            catalog_unavailable = (
                "indexed_catalog" in failed_sources
                or "gemini_db" in failed_sources
                or self._is_placeholder_only(primary_products)
            )
            if catalog_unavailable or (should_supplement is not None and should_supplement(primary_products)):
                logger.info(
                    "Too few usable catalog matches; searching live connectors: %s",
                    [c.name for c in extra],
                )
                fb_outcomes = await asyncio.gather(*(self._run_connector(c, intent, limit_per_source) for c in extra))
                for name, items, stat in fb_outcomes:
                    connector_stats.append(stat)
                    if items is None:
                        failed_sources.append(name)
                        continue
                    for p in items:
                        # The live listing supersedes the indexed copy, including its price.
                        deduped[p.id] = p

        products = list(deduped.values())
        if use_cache and products:
            await self._cache.set_json(
                cache_key,
                {
                    "products": [p.model_dump(mode="json") for p in products],
                    "failed_sources": failed_sources,
                    "connector_stats": connector_stats,
                },
                ttl_seconds=self._cache_ttl,
            )

        return ParallelSearchResult(
            products=products,
            failed_sources=failed_sources,
            cache_hit=False,
            connector_stats=connector_stats,
        )
