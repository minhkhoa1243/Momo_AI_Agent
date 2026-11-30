from __future__ import annotations

import time
from dataclasses import dataclass

from app.browser_agent import VisualBrowserAgent
from app.config import Settings, get_settings
from app.connectors import (
    AccesstradeTikTokConnector,
    AgenticWebExtractor,
    BaseConnector,
    IndexedCatalogConnector,
    LazadaAffiliateConnector,
    SerperShoppingConnector,
    ShopeeAffiliateConnector,
    TikiPublicConnector,
    WooCommerceStoreConnector,
)
from app.harness import HarnessStore, MomoHarness2Engine
from app.pipeline import (
    AgentOrchestrator,
    IntentParser,
    OutfitToolsService,
    ParallelSearchEngine,
    RankingEngine,
)
from app.providers import (
    CacheProvider,
    CatalogRepository,
    LLMProvider,
    ObservabilityService,
    build_cache_provider,
    build_catalog_repository,
    build_llm_provider,
)


@dataclass
class AppContainer:
    settings: Settings
    started_at: float
    llm: LLMProvider
    cache: CacheProvider
    repo: CatalogRepository
    observability: ObservabilityService
    connectors: list[BaseConnector]
    extractor: AgenticWebExtractor
    intent_parser: IntentParser
    search_engine: ParallelSearchEngine
    ranking_engine: RankingEngine
    orchestrator: AgentOrchestrator
    outfit_tools: OutfitToolsService
    harness_store: HarnessStore
    harness_engine: MomoHarness2Engine
    visual_browser_agent: VisualBrowserAgent


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    llm = build_llm_provider(cfg)
    cache = build_cache_provider(cfg)
    repo = build_catalog_repository(cfg)
    obs = ObservabilityService(cfg, repo)

    is_cloud_runtime = cfg.app_env.lower() in {"production", "cloud"}
    # When running in production/cloud without Supabase, automatically enable live Tiki search
    # so users still get real products, real images, and real links instead of placeholder SQLite demo cards.
    auto_live_tiki = cfg.enable_live_tiki or (is_cloud_runtime and repo.name != "supabase")

    # Non-Affiliate-First Real-Time Connectors
    connectors: list[BaseConnector] = [
        IndexedCatalogConnector(repo=repo, llm=llm),
        TikiPublicConnector(enabled=auto_live_tiki, timeout_seconds=cfg.source_timeout_seconds),
        WooCommerceStoreConnector(
            enabled_live=cfg.enable_live_woocommerce,
            timeout_seconds=cfg.source_timeout_seconds,
        ),
        SerperShoppingConnector(
            api_key=cfg.serper_api_key,
            timeout_seconds=cfg.source_timeout_seconds,
        ),
    ]

    fallback_connectors: list[BaseConnector] = []
    if is_cloud_runtime:
        fallback_connectors.append(TikiPublicConnector(enabled=True, timeout_seconds=cfg.source_timeout_seconds))

    # Legacy Affiliate Connectors — disabled by default unless explicitly opted in
    if cfg.enable_affiliate_connectors:
        connectors.extend(
            [
                ShopeeAffiliateConnector(
                    app_id=cfg.shopee_affiliate_app_id,
                    secret=cfg.shopee_affiliate_secret,
                    timeout_seconds=cfg.source_timeout_seconds,
                ),
                LazadaAffiliateConnector(
                    app_key=cfg.lazada_app_key,
                    app_secret=cfg.lazada_app_secret,
                    timeout_seconds=cfg.source_timeout_seconds,
                ),
                AccesstradeTikTokConnector(
                    api_token=cfg.accesstrade_api_token,
                    timeout_seconds=cfg.source_timeout_seconds,
                ),
            ]
        )

    extractor = AgenticWebExtractor(
        llm=llm,
        enable_crawl4ai=cfg.enable_crawl4ai,
        enable_jina_reader=cfg.enable_jina_reader,
        timeout_seconds=cfg.extractor_timeout_seconds,
    )
    intent_parser = IntentParser(llm=llm)
    search_engine = ParallelSearchEngine(
        connectors=connectors,
        cache=cache,
        timeout_seconds=cfg.source_timeout_seconds,
        cache_ttl_seconds=cfg.search_cache_ttl_seconds,
        fallback_connectors=fallback_connectors,
    )
    ranking_engine = RankingEngine()
    orchestrator = AgentOrchestrator(
        intent_parser=intent_parser,
        search_engine=search_engine,
        ranking_engine=ranking_engine,
        repo=repo,
        llm=llm,
        observability=obs,
    )
    outfit_tools = OutfitToolsService(search_engine=search_engine, ranking_engine=ranking_engine)
    harness_store = HarnessStore(cfg.resolved_harness2_store_dir)
    harness_engine = MomoHarness2Engine(
        store=harness_store,
        llm=llm,
        mode=cfg.harness2_mode,
        recursion_k=cfg.harness2_recursion_k,
    )
    visual_browser_agent = VisualBrowserAgent(
        llm=llm,
        harness_store=harness_store,
        repo=repo,
        llm_mode=cfg.normalized_llm_mode,
        timeout_ms=cfg.browser_timeout_ms,
    )

    return AppContainer(
        settings=cfg,
        started_at=time.monotonic(),
        llm=llm,
        cache=cache,
        repo=repo,
        observability=obs,
        connectors=connectors,
        extractor=extractor,
        intent_parser=intent_parser,
        search_engine=search_engine,
        ranking_engine=ranking_engine,
        orchestrator=orchestrator,
        outfit_tools=outfit_tools,
        harness_store=harness_store,
        harness_engine=harness_engine,
        visual_browser_agent=visual_browser_agent,
    )
