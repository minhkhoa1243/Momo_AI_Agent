from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.connectors.base import BaseConnector
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.cache import CacheProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product

logger = logging.getLogger(__name__)

_GEMINI_LIVE_CONNECTORS = frozenset({"gemini_web_search", "shopee_tiktok_search"})
_LIVE_PRECEDENCE_CONNECTORS = frozenset(
    {
        "tiki_live",
        "shopee_tiktok_search",
        "gemini_web_search",
        "local_brand_json",
        "shopify_storefront",
        "woocommerce_store",
        "rvb_store",
        "hi_store",
        "serper_shopping",
    }
)


@dataclass
class ParallelSearchResult:
    products: list[Product] = field(default_factory=list)
    failed_sources: list[str] = field(default_factory=list)
    cache_hit: bool = False
    connector_stats: list[dict[str, Any]] = field(default_factory=list)
    strategy_used: str = "live_first"
    budget_reason: str = "live_first"


class ParallelSearchEngine:
    """
    B7: Queries all enabled connectors concurrently with strict per-source timeout (5s).
    A single failing or slow marketplace never blocks results from the remaining sources.
    Integrates ApiBudgetGovernor to run live cross-platform searches first when quota is healthy,
    and automatically switch to DB + zero-LLM connectors when session/global API usage is high.
    """

    def __init__(
        self,
        connectors: list[BaseConnector],
        cache: CacheProvider,
        timeout_seconds: float = 5.0,
        cache_ttl_seconds: int = 300,
        fallback_connectors: list[BaseConnector] | None = None,
        api_budget: ApiBudgetGovernor | None = None,
        affiliate_rewriter: Callable[[Product], Product] | None = None,
    ):
        self._connectors = connectors
        self._fallback_connectors = list(fallback_connectors or [])
        self._cache = cache
        self._timeout = timeout_seconds
        self._cache_ttl = cache_ttl_seconds
        self._api_budget = api_budget
        self._affiliate_rewriter = affiliate_rewriter

    def _apply_affiliate(self, products: list[Product]) -> list[Product]:
        if self._affiliate_rewriter is None:
            return products
        return [self._affiliate_rewriter(p) for p in products]

    @staticmethod
    def _cache_key(
        intent: ParsedIntent,
        limit_per_source: int,
        supplement_sparse: bool,
        all_sources: bool = False,
        connector_timeout_cap_seconds: float | None = None,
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
        if connector_timeout_cap_seconds is not None:
            key_payload["connector_timeout_cap_seconds"] = connector_timeout_cap_seconds
        digest = hashlib.sha256(json.dumps(key_payload, sort_keys=True).encode("utf-8")).hexdigest()[:20]
        return f"momo:search:v4:{digest}"

    async def _run_connector(
        self,
        connector: BaseConnector,
        intent: ParsedIntent,
        limit: int,
        *,
        session_key: str = "anon",
        timeout_cap_seconds: float | None = None,
    ) -> tuple[str, list[Product] | None, dict[str, Any]]:
        if self._api_budget is not None and self._api_budget.is_connector_cooled_down(connector.name):
            return (
                connector.name,
                [],
                {
                    "connector": connector.name,
                    "status": "skipped_cooldown",
                    "raw_count": 0,
                    "latency_ms": 0,
                    "error": None,
                },
            )
        timeout = max(self._timeout, float(getattr(connector, "timeout_seconds", self._timeout)))
        if timeout_cap_seconds is not None:
            timeout = min(timeout, timeout_cap_seconds)
        t0 = time.perf_counter()
        if self._api_budget is not None and connector.name in _GEMINI_LIVE_CONNECTORS:
            backends = list(getattr(connector, "active_backends", []))
            if connector.name == "gemini_web_search" or backends == ["gemini_grounding"]:
                self._api_budget.record_api_call(session_key, kind="live_search")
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
            if self._api_budget is not None:
                if connector.name in _GEMINI_LIVE_CONNECTORS and ApiBudgetGovernor.is_rate_limit_error(exc):
                    self._api_budget.record_rate_limit("gemini")
                elif "403" in str(exc) and connector.name in {
                    "tiki_live",
                    "woocommerce_store",
                    "rvb_store",
                    "hi_store",
                }:
                    self._api_budget.record_connector_block(connector.name, err)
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

    def _uses_only_gemini_grounding(self, connector: BaseConnector) -> bool:
        if connector.name == "gemini_web_search":
            return True
        if connector.name == "shopee_tiktok_search":
            backends = list(getattr(connector, "active_backends", []))
            return backends == ["gemini_grounding"]
        return False

    async def search(
        self,
        intent: ParsedIntent,
        limit_per_source: int = 60,
        use_cache: bool = True,
        *,
        should_supplement: Callable[[list[Product]], bool] | None = None,
        all_sources: bool = False,
        strategy: Literal["auto", "live_first", "db_connectors"] = "auto",
        session_key: str = "anon",
        connector_timeout_cap_seconds: float | None = None,
    ) -> ParallelSearchResult:
        if strategy == "auto":
            if intent.require_studio_ready:
                eff_strategy, budget_reason = "db_connectors", "studio_fast_db"
            elif self._api_budget is not None:
                eff_strategy, budget_reason = self._api_budget.recommended_search_mode(session_key)
            else:
                eff_strategy, budget_reason = "live_first", "live_first"
        else:
            eff_strategy = strategy
            budget_reason = strategy

        cache_key = self._cache_key(
            intent, limit_per_source, should_supplement is not None, all_sources, connector_timeout_cap_seconds
        )
        if use_cache:
            cached = await self._cache.get_json(cache_key)
            if cached is not None:
                cached_prods = self._apply_affiliate([Product.model_validate(p) for p in cached.get("products", [])])
                return ParallelSearchResult(
                    products=cached_prods,
                    failed_sources=cached.get("failed_sources", []),
                    cache_hit=True,
                    connector_stats=cached.get("connector_stats", []),
                    strategy_used=cached.get("strategy_used", eff_strategy),
                    budget_reason="cache_hit",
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

        # Enforce session/global API budget: when over budget or in 429 cooldown, drop Gemini-backed live
        # search connectors so requests rely on DB + zero-LLM store connectors without burning quota!
        if eff_strategy == "db_connectors":
            active = [c for c in active if not self._uses_only_gemini_grounding(c)]
            extra = [c for c in extra if not self._uses_only_gemini_grounding(c)]
        else:
            # Avoid burning 3x Gemini Grounding RPM in parallel: when `gemini_web_search` is available and
            # `shopee_tiktok_search` has NO non-Gemini backend (Serper/CSE), keep 1 consolidated Gemini Grounding
            # call (unless user explicitly requested ONLY Shopee/TikTok).
            only_shopee_tiktok = bool(intent.include_sources) and all(
                s.value in {"shopee", "tiktok_shop"} for s in intent.include_sources
            )
            has_gemini_web = any(c.name == "gemini_web_search" for c in (*active, *extra))
            if has_gemini_web and not only_shopee_tiktok:
                extra = [
                    c for c in extra if not (c.name == "shopee_tiktok_search" and self._uses_only_gemini_grounding(c))
                ]
                active = [
                    c for c in active if not (c.name == "shopee_tiktok_search" and self._uses_only_gemini_grounding(c))
                ]

        # When the user explicitly targets specific platform(s), promote matching live connectors from
        # `extra` into `active` so the first search wave hits dedicated platform APIs immediately.
        if intent.include_sources and not intent.require_studio_ready:
            requested_vals = {s.value for s in intent.include_sources}
            promote_names: set[str] = set()
            if requested_vals & {"shopee", "tiktok_shop"}:
                promote_names.add("shopee_tiktok_search")
            if "tiki" in requested_vals:
                promote_names.add("tiki_live")
            if "local_brand" in requested_vals:
                promote_names.add("shopify_storefront")
            if promote_names:
                promoted = [c for c in extra if c.name in promote_names]
                if promoted:
                    active.extend(promoted)
                    drop_extra = set(promote_names)
                    if requested_vals <= {"shopee", "tiktok_shop"}:
                        drop_extra.add("gemini_web_search")
                    extra = [c for c in extra if c.name not in drop_extra]

        if all_sources:
            active.extend(extra)
            extra = []

        tasks = [
            self._run_connector(
                c, intent, limit_per_source, session_key=session_key, timeout_cap_seconds=connector_timeout_cap_seconds
            )
            for c in active
        ]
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
                if p.id not in deduped or name in _LIVE_PRECEDENCE_CONNECTORS:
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
                fb_outcomes = await asyncio.gather(
                    *(
                        self._run_connector(
                            c,
                            intent,
                            limit_per_source,
                            session_key=session_key,
                            timeout_cap_seconds=connector_timeout_cap_seconds,
                        )
                        for c in extra
                    )
                )
                for name, items, stat in fb_outcomes:
                    connector_stats.append(stat)
                    if items is None:
                        failed_sources.append(name)
                        continue
                    for p in items:
                        # The live listing supersedes the indexed copy, including its price.
                        deduped[p.id] = p

        products = self._apply_affiliate(list(deduped.values()))
        if use_cache and products:
            await self._cache.set_json(
                cache_key,
                {
                    "products": [p.model_dump(mode="json") for p in products],
                    "failed_sources": failed_sources,
                    "connector_stats": connector_stats,
                    "strategy_used": eff_strategy,
                },
                ttl_seconds=self._cache_ttl,
            )

        return ParallelSearchResult(
            products=products,
            failed_sources=failed_sources,
            cache_hit=False,
            connector_stats=connector_stats,
            strategy_used=eff_strategy,
            budget_reason=budget_reason,
        )
