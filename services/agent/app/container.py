from __future__ import annotations

import time
from dataclasses import dataclass

from app.browser_agent import VisualBrowserAgent
from app.config import Settings, get_settings
from app.connectors import (
    AccesstradeDatafeedsConnector,
    AccesstradeTikTokConnector,
    AgenticWebExtractor,
    BaseConnector,
    GeminiDatabaseConnector,
    GeminiWebSearchConnector,
    IndexedCatalogConnector,
    LazadaAffiliateConnector,
    MarketplacePublicSearchConnector,
    SerperShoppingConnector,
    ShopeeAffiliateConnector,
    TikiPublicConnector,
    WooCommerceStoreConnector,
)
from app.connectors.hi_store import HiStoreConnector
from app.connectors.rvb_store import RVBStoreConnector
from app.connectors.shopify_haravan import ShopifyHaravanConnector
from app.connectors.shopify_storefront import ShopifyStorefrontSearchConnector
from app.harness import HarnessStore, MomoHarness2Engine
from app.pipeline import (
    AgentOrchestrator,
    IntentParser,
    MomoAgentRuntime,
    OutfitToolsService,
    ParallelSearchEngine,
    RankingEngine,
)
from app.providers import (
    ApiBudgetGovernor,
    ApiKeyPool,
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
    api_budget: ApiBudgetGovernor
    key_pools: dict[str, ApiKeyPool]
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
    key_pools: dict[str, ApiKeyPool] = {}
    pool_kwargs = {
        "rate_limit_cooldown_seconds": cfg.api_budget_429_cooldown_seconds,
        "timeout_cooldown_seconds": cfg.api_key_timeout_cooldown_seconds,
        "auth_cooldown_seconds": cfg.api_key_auth_cooldown_seconds,
    }
    if cfg.uses_gemini:
        key_pools["gemini"] = ApiKeyPool("gemini", cfg.all_gemini_api_keys, **pool_kwargs)
    if cfg.uses_openai:
        key_pools["openai"] = ApiKeyPool("openai", cfg.all_openai_api_keys, **pool_kwargs)
    if cfg.all_serper_api_keys:
        key_pools["serper"] = ApiKeyPool("serper", cfg.all_serper_api_keys, **pool_kwargs)
    if cfg.all_google_cse_api_keys:
        key_pools["google_cse"] = ApiKeyPool("google_cse", cfg.all_google_cse_api_keys, **pool_kwargs)

    llm = build_llm_provider(cfg, key_pools=key_pools)
    cache = build_cache_provider(cfg)
    repo = build_catalog_repository(cfg)
    obs = ObservabilityService(cfg, repo)
    api_budget = ApiBudgetGovernor(
        session_live_limit=cfg.api_budget_session_live_limit,
        session_total_limit=cfg.api_budget_session_total_limit,
        session_window_seconds=cfg.api_budget_session_window_seconds,
        global_rpm_limit=cfg.api_budget_global_rpm_limit,
        rate_limit_cooldown_seconds=cfg.api_budget_429_cooldown_seconds,
        connector_block_cooldown_seconds=cfg.connector_block_cooldown_seconds,
        gemini_key_pool=key_pools.get("gemini"),
    )

    is_cloud_runtime = cfg.app_env.lower() in {"production", "cloud"}
    auto_live_tiki = cfg.enable_live_tiki or (is_cloud_runtime and repo.name != "supabase")
    brand_shops_enabled = cfg.enable_live_local_brands if cfg.enable_live_local_brands is not None else is_cloud_runtime
    # Named stores can be queried individually. Broad WooCommerce search with Supabase is opt-in.
    wide_woocommerce_search = (
        cfg.enable_live_woocommerce
        or cfg.enable_live_local_brands is True
        or (brand_shops_enabled and repo.name != "supabase")
    )

    extractor = AgenticWebExtractor(
        llm=llm,
        enable_crawl4ai=cfg.enable_crawl4ai,
        enable_jina_reader=cfg.enable_jina_reader,
        timeout_seconds=cfg.extractor_timeout_seconds,
    )
    gemini_db = GeminiDatabaseConnector(
        repo=repo,
        llm=llm,
        enabled=cfg.enable_gemini_db_connector and cfg.uses_gemini,
        timeout_seconds=max(cfg.source_timeout_seconds, 6.0),
        api_budget=api_budget,
    )
    gemini_web = GeminiWebSearchConnector(
        api_key=cfg.all_gemini_api_keys[0] if cfg.uses_gemini else "",
        model=cfg.gemini_model,
        enabled=cfg.enable_gemini_web_search and cfg.uses_gemini,
        timeout_seconds=cfg.gemini_web_search_timeout_seconds,
        key_pool=key_pools.get("gemini"),
        fallback_models=cfg.gemini_fallback_model_list,
    )
    marketplace_search = MarketplacePublicSearchConnector(
        gemini_api_key=cfg.all_gemini_api_keys[0] if cfg.uses_gemini else "",
        gemini_model=cfg.gemini_model,
        serper_api_key=cfg.all_serper_api_keys[0] if cfg.all_serper_api_keys else "",
        google_cse_api_key=cfg.all_google_cse_api_keys[0] if cfg.all_google_cse_api_keys else "",
        google_cse_cx=cfg.google_cse_cx,
        enabled=cfg.enable_non_affiliate_marketplace_search,
        timeout_seconds=cfg.marketplace_search_timeout_seconds,
        gemini_key_pool=key_pools.get("gemini"),
        serper_key_pool=key_pools.get("serper"),
        google_cse_key_pool=key_pools.get("google_cse"),
        gemini_fallback_models=cfg.gemini_fallback_model_list,
    )

    # Non-Affiliate-First Real-Time Connectors:
    # When Gemini is active, GeminiDatabaseConnector leads DB retrieval (with query planning & semantic filtering);
    # otherwise fall back cleanly to IndexedCatalogConnector.
    primary_db_connector: BaseConnector = (
        gemini_db if gemini_db.is_enabled else IndexedCatalogConnector(repo=repo, llm=llm)
    )
    brand_shops = ShopifyHaravanConnector(enabled_live=brand_shops_enabled, timeout_seconds=cfg.source_timeout_seconds)
    connectors: list[BaseConnector] = [
        SerperShoppingConnector(
            api_key=cfg.all_serper_api_keys[0] if cfg.all_serper_api_keys else "",
            timeout_seconds=cfg.serper_search_timeout_seconds,
            key_pool=key_pools.get("serper"),
            extractor=extractor,
        ),
        primary_db_connector,
        brand_shops,
        TikiPublicConnector(enabled=auto_live_tiki, timeout_seconds=cfg.source_timeout_seconds),
        WooCommerceStoreConnector(
            enabled_live=cfg.enable_live_woocommerce or brand_shops_enabled,
            timeout_seconds=max(cfg.source_timeout_seconds, 12.0),
            brand_only=not wide_woocommerce_search,
        ),
        RVBStoreConnector(enabled=brand_shops_enabled, timeout_seconds=cfg.source_timeout_seconds),
        HiStoreConnector(enabled=brand_shops_enabled, timeout_seconds=max(cfg.source_timeout_seconds, 9.0)),
    ]

    fallback_connectors: list[BaseConnector] = []
    if is_cloud_runtime:
        fallback_connectors.append(TikiPublicConnector(enabled=True, timeout_seconds=cfg.source_timeout_seconds))
    if marketplace_search.is_enabled:
        fallback_connectors.append(marketplace_search)
    if gemini_web.is_enabled:
        fallback_connectors.append(gemini_web)
    shopify_enabled = cfg.enable_live_shopify if cfg.enable_live_shopify is not None else is_cloud_runtime
    shopify_storefront = (
        ShopifyStorefrontSearchConnector(timeout_seconds=cfg.source_timeout_seconds) if shopify_enabled else None
    )
    if shopify_storefront is not None:
        fallback_connectors.append(shopify_storefront)

    # Optional Affiliate & AccessTrade Connectors — enable via ENABLE_AFFILIATE_CONNECTORS=true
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
                    timeout_seconds=max(cfg.source_timeout_seconds, 6.0),
                    pub_id=cfg.accesstrade_pub_id,
                    tiktok_campaign_id=cfg.accesstrade_tiktok_campaign_id,
                ),
                AccesstradeDatafeedsConnector(
                    api_token=cfg.accesstrade_api_token,
                    timeout_seconds=max(cfg.source_timeout_seconds, 6.0),
                ),
            ]
        )

    affiliate_rewriter = None
    if cfg.enable_affiliate_connectors and cfg.accesstrade_pub_id.strip():
        from app.connectors.affiliate import build_accesstrade_deeplink, parse_accesstrade_domain_campaigns
        from app.schemas.product import ProductSource

        pub_id = cfg.accesstrade_pub_id.strip()
        campaign_ids = {
            src: cid.strip()
            for src, cid in (
                (ProductSource.TIKTOK_SHOP, cfg.accesstrade_tiktok_campaign_id),
                (ProductSource.TIKI, cfg.accesstrade_tiki_campaign_id),
                (ProductSource.SHOPEE, cfg.accesstrade_shopee_campaign_id),
                (ProductSource.LAZADA, cfg.accesstrade_lazada_campaign_id),
            )
            if cid and cid.strip()
        }
        domain_campaigns = parse_accesstrade_domain_campaigns(cfg.accesstrade_domain_campaigns)

        def _rewrite_affiliate(product):
            if product.affiliate_url:
                return product
            deep = build_accesstrade_deeplink(
                product.url,
                product.source,
                pub_id,
                campaign_ids=campaign_ids,
                domain_campaigns=domain_campaigns,
            )
            return product.model_copy(update={"affiliate_url": deep}) if deep else product

        affiliate_rewriter = _rewrite_affiliate

    intent_parser = IntentParser(llm=llm, find_brand=repo.find_brand)
    search_engine = ParallelSearchEngine(
        connectors=connectors,
        cache=cache,
        timeout_seconds=cfg.source_timeout_seconds,
        cache_ttl_seconds=cfg.search_cache_ttl_seconds,
        fallback_connectors=fallback_connectors,
        api_budget=api_budget,
        affiliate_rewriter=affiliate_rewriter,
    )
    ranking_engine = RankingEngine()
    outfit_tools = OutfitToolsService(search_engine=search_engine, ranking_engine=ranking_engine)
    tiki_live_tool = TikiPublicConnector(
        enabled=auto_live_tiki or is_cloud_runtime,
        timeout_seconds=cfg.source_timeout_seconds,
    )
    agent_runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=ranking_engine,
        observability=obs,
        gemini_db=gemini_db,
        gemini_web=gemini_web,
        tiki_live=tiki_live_tool,
        extractor=extractor,
        outfit_tools=outfit_tools,
        thinking_level=cfg.gemini_thinking_level,
        enabled=cfg.enable_agent_runtime,
        max_steps=cfg.agent_max_steps,
        total_timeout_seconds=cfg.agent_timeout_seconds,
        intent_parser=intent_parser,
        brand_shops=brand_shops,
        shopify_storefront=shopify_storefront,
        marketplace_search=marketplace_search,
        search_engine=search_engine,
        api_budget=api_budget,
        all_connectors=[*connectors, *fallback_connectors],
    )
    orchestrator = AgentOrchestrator(
        intent_parser=intent_parser,
        search_engine=search_engine,
        ranking_engine=ranking_engine,
        repo=repo,
        llm=llm,
        observability=obs,
        agent_runtime=agent_runtime,
        outfit_tools=outfit_tools,
        api_budget=api_budget,
    )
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
        api_budget=api_budget,
        key_pools=key_pools,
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
