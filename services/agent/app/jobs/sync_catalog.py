from __future__ import annotations

import argparse
import asyncio
import logging

from app.config import get_settings
from app.connectors import (
    AgenticWebExtractor,
    ApifyManagedConnector,
    SerperShoppingConnector,
    ShopifyHaravanConnector,
    TikiPublicConnector,
    WooCommerceStoreConnector,
    YodyPublicConnector,
)
from app.jobs.seed_demo import get_demo_products
from app.providers import build_catalog_repository, build_llm_provider
from app.schemas.product import Product, ProductSource

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

TIKI_SYNC_KEYWORDS = [
    "áo khoác bomber nam",
    "áo thun trắng basic nam",
    "quần jean ống rộng nữ",
    "giày sneaker trắng",
    "áo sơ mi công sở nam",
    "túi tote vải canvas",
    "váy midi đen dự tiệc",
    "quần tây nam công sở",
]


async def run_sync(
    include_demo: bool = True,
    sync_tiki: bool = False,
    sync_local_brands: bool = False,
    sync_woocommerce: bool = False,
    sync_yody: bool = False,
    serper_queries: list[str] | None = None,
    extract_urls: list[str] | None = None,
    apify_shopee_dataset: str = "",
) -> int:
    """
    B4 & B5 Non-Affiliate Cloud Ingestion Cron Job:
    Runs on GitHub Actions / Railway cron with ZERO dependency on team laptops or affiliate approval.
    Writes normalized products directly into Supabase (or local SQLite in dev).
    """
    settings = get_settings()
    repo = build_catalog_repository(settings)
    llm = build_llm_provider(settings)
    collected: list[Product] = []

    if include_demo:
        demo = get_demo_products()
        collected.extend(demo)
        logger.info("Loaded %d curated demo products.", len(demo))

    if sync_local_brands:
        lb_connector = ShopifyHaravanConnector()
        lb_items = await lb_connector.sync_all(limit_per_brand=30)
        collected.extend(lb_items)
        logger.info("Synced %d products from Haravan/Sapo/Shopify VN local brands.", len(lb_items))

    if sync_woocommerce:
        wc_connector = WooCommerceStoreConnector()
        wc_items = await wc_connector.sync_all(limit_per_store=25)
        collected.extend(wc_items)
        logger.info("Synced %d products from WooCommerce VN stores (LaForce, Gento).", len(wc_items))

    if sync_yody:
        yody_connector = YodyPublicConnector()
        yody_items = await yody_connector.sync_catalog(limit=40)
        collected.extend(yody_items)
        logger.info("Synced %d products from Yody public catalog API.", len(yody_items))

    if sync_tiki:
        tiki = TikiPublicConnector(enabled=True)
        tiki_count = 0
        for kw in TIKI_SYNC_KEYWORDS:
            try:
                items = await tiki.fetch_by_keyword(kw, limit=20)
                collected.extend(items)
                tiki_count += len(items)
                await asyncio.sleep(0.6)  # polite rate limit
            except Exception as exc:
                logger.warning("Tiki sync failed for '%s': %s", kw, exc)
        logger.info("Finished Tiki sync batch (%d products).", tiki_count)

    if serper_queries and settings.serper_api_key:
        serper = SerperShoppingConnector(api_key=settings.serper_api_key)
        serper_count = 0
        for q in serper_queries:
            try:
                items = await serper.fetch_by_keyword(q, limit=20)
                collected.extend(items)
                serper_count += len(items)
            except Exception as exc:
                logger.warning("Serper Google Shopping sync failed for '%s': %s", q, exc)
        logger.info("Loaded %d items from Serper Google Shopping VN.", serper_count)

    if extract_urls:
        extractor = AgenticWebExtractor(
            llm=llm,
            enable_crawl4ai=settings.enable_crawl4ai,
            enable_jina_reader=settings.enable_jina_reader,
        )
        for url in extract_urls:
            try:
                extracted = await extractor.extract_url(url)
                if extracted.price > 0:
                    collected.append(extractor.to_canonical_product(extracted))
            except Exception as exc:
                logger.warning("Agentic extraction failed for %s: %s", url, exc)

    if apify_shopee_dataset and settings.apify_api_token:
        apify = ApifyManagedConnector(api_token=settings.apify_api_token)
        apify_items = await apify.fetch_dataset_items(apify_shopee_dataset, ProductSource.SHOPEE, limit=300)
        collected.extend(apify_items)
        logger.info("Loaded %d items from Apify Shopee dataset.", len(apify_items))

<<<<<<< HEAD
    # Compute 768-dim text embeddings with the configured backend (EMBEDDING_PROVIDER, default = chat provider).
    # Query-time embeddings use the same `llm.embed_text`, so catalog and query vectors share one space.
    if repo.name == "supabase" and llm.embedding_backend is not None:
=======
    # Store vectors for hybrid retrieval. Cloud pgvector uses its configured 768d models;
    # local SQLite accepts vectors from any configured embedding provider.
    should_embed = (repo.name == "supabase" and llm.name in {"gemini", "openai"}) or (
        repo.name == "sqlite" and llm.name in {"gemini", "openai", "ollama", "hybrid"}
    )
    if should_embed:
>>>>>>> f7100dddb3bff14c2ce88ab04e809e0a1a128f6e
        for p in collected:
            if p.text_embedding is None:
                p.text_embedding = await llm.embed_text(f"{p.title} {p.brand or ''} {p.category}")
                if p.text_embedding is None:
                    logger.warning(
                        "Embedding backend '%s' returned no vector; skipping embeddings for the rest of this sync.",
                        llm.embedding_backend,
                    )
                    break

    upserted = await repo.upsert_products(collected)
    total = await repo.count_products()
    logger.info("Sync complete: upserted=%d, total_catalog=%d (backend=%s)", upserted, total, repo.name)
    return upserted


def main() -> None:
    parser = argparse.ArgumentParser(description="MOMO AI Agent Non-Affiliate Cloud Catalog Sync Job (B4/B5)")
    parser.add_argument("--include-demo", action="store_true", help="Upsert curated demo products")
    parser.add_argument("--sync-tiki", action="store_true", help="Fetch public Tiki listings")
    parser.add_argument("--sync-local-brands", action="store_true", help="Fetch Haravan/Sapo/Shopify VN local brands")
    parser.add_argument("--sync-woocommerce", action="store_true", help="Fetch WooCommerce Store API VN brands")
    parser.add_argument("--sync-yody", action="store_true", help="Fetch Yody public JSON catalog")
    parser.add_argument(
        "--sync-all-public", action="store_true", help="Run all verified non-affiliate public connectors"
    )
    parser.add_argument("--serper-query", action="append", default=[], help="Optional Serper Google Shopping VN query")
    parser.add_argument(
        "--extract-url", action="append", default=[], help="Extract specific local brand URL via Web Agent"
    )
    parser.add_argument("--apify-shopee-dataset", default="", help="Optional Apify dataset ID")
    args = parser.parse_args()

    all_pub = args.sync_all_public
    any_source = (
        all_pub
        or args.sync_tiki
        or args.sync_local_brands
        or args.sync_woocommerce
        or args.sync_yody
        or bool(args.serper_query)
        or bool(args.extract_url)
    )
    asyncio.run(
        run_sync(
            include_demo=args.include_demo or not any_source,
            sync_tiki=args.sync_tiki or all_pub,
            sync_local_brands=args.sync_local_brands or all_pub,
            sync_woocommerce=args.sync_woocommerce or all_pub,
            sync_yody=args.sync_yody or all_pub,
            serper_queries=args.serper_query,
            extract_urls=args.extract_url,
            apify_shopee_dataset=args.apify_shopee_dataset,
        )
    )


if __name__ == "__main__":
    main()
