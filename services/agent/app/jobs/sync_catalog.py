from __future__ import annotations

import argparse
import asyncio
import logging

from app.config import get_settings
from app.connectors import (
    AgenticWebExtractor,
    ApifyManagedConnector,
    MarketplacePublicSearchConnector,
    SerperShoppingConnector,
    ShopifyHaravanConnector,
    TikiPublicConnector,
    WooCommerceStoreConnector,
    YodyPublicConnector,
)
from app.jobs.seed_demo import get_demo_products
from app.providers import build_catalog_repository, build_llm_provider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

TIKI_SYNC_KEYWORDS = [
    # Tops
    "áo thun trắng basic nam",
    "áo thun nữ form rộng",
    "áo sơ mi công sở nam",
    "áo sơ mi nữ đi làm",
    "áo polo nam thoáng mát",
    "áo len cổ lọ nữ",
    # Outerwear
    "áo khoác bomber nam",
    "áo khoác blazer nữ công sở",
    "áo hoodie unisex nỉ bông",
    "áo khoác cardigan len nữ",
    "áo khoác gió chống nắng",
    # Bottoms
    "quần jean ống rộng nữ",
    "quần tây nam công sở",
    "quần kaki nam ống suông",
    "quần cargo túi hộp nam",
    "quần short kaki nam",
    "chân váy xếp ly nữ",
    # Dresses
    "váy midi đen dự tiệc",
    "đầm công sở nữ thanh lịch",
    "váy hoa nhí đi biển",
    # Shoes
    "giày sneaker trắng",
    "giày chạy bộ thể thao",
    "giày loafer da nam",
    "giày cao gót nữ công sở",
    # Bags & Accessories
    "túi tote vải canvas",
    "túi đeo chéo nữ thời trang",
    "balo laptop thời trang",
    "mũ lưỡi trai unisex",
    "kính mát thời trang",
    "thắt lưng da nam",
]


async def run_sync(
    include_demo: bool = True,
    sync_tiki: bool = False,
    sync_local_brands: bool = False,
    sync_woocommerce: bool = False,
    sync_yody: bool = False,
    sync_shopee_tiktok: bool = False,
    serper_queries: list[str] | None = None,
    extract_urls: list[str] | None = None,
    apify_shopee_dataset: str = "",
    apify_tiktok_dataset: str = "",
) -> int:
    """
    B4 & B5 Non-Affiliate Cloud Ingestion Cron Job:
    Runs on GitHub Actions / Railway cron with ZERO dependency on team laptops or affiliate approval.
    Writes normalized products directly into Supabase (or local SQLite in dev).
    """
    settings = get_settings()
    repo = build_catalog_repository(settings)
    if settings.app_env.strip().lower() in {"cloud", "production"} and repo.name != "supabase":
        raise RuntimeError("Cloud catalog sync requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
    llm = build_llm_provider(settings)
    collected: list[Product] = []

    if include_demo:
        demo = get_demo_products()
        collected.extend(demo)
        logger.info("Loaded %d curated demo products.", len(demo))

    if sync_local_brands:
        lb_connector = ShopifyHaravanConnector()
        lb_items = await lb_connector.sync_all(limit_per_brand=50)
        collected.extend(lb_items)
        logger.info("Synced %d products from Haravan/Sapo/Shopify VN local brands.", len(lb_items))

    if sync_woocommerce:
        wc_connector = WooCommerceStoreConnector()
        wc_items = await wc_connector.sync_all(limit_per_store=40)
        collected.extend(wc_items)
        logger.info("Synced %d products from WooCommerce VN stores (LaForce, Gento).", len(wc_items))

    if sync_yody:
        yody_connector = YodyPublicConnector()
        yody_items = await yody_connector.sync_catalog(limit=80)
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

    if sync_shopee_tiktok:
        mkt = MarketplacePublicSearchConnector(
            gemini_api_key=settings.gemini_api_key if settings.uses_gemini else "",
            gemini_model=settings.gemini_model,
            serper_api_key=settings.serper_api_key,
            google_cse_api_key=settings.google_cse_api_key,
            google_cse_cx=settings.google_cse_cx,
            enabled=True,
            timeout_seconds=max(settings.marketplace_search_timeout_seconds, 12.0),
        )
        if mkt.is_enabled:
            mkt_count = 0
            for kw in TIKI_SYNC_KEYWORDS:
                try:
                    items = await mkt.search(ParsedIntent(raw_query=kw, keywords_vi=[kw]), limit=12)
                    collected.extend(items)
                    mkt_count += len(items)
                    await asyncio.sleep(0.5)
                except Exception as exc:
                    logger.warning("Shopee/TikTok Shop non-affiliate sync failed for '%s': %s", kw, exc)
            logger.info("Finished non-affiliate Shopee & TikTok Shop sync (%d products).", mkt_count)

    if apify_shopee_dataset and settings.apify_api_token:
        apify = ApifyManagedConnector(api_token=settings.apify_api_token)
        apify_items = await apify.fetch_dataset_items(apify_shopee_dataset, ProductSource.SHOPEE, limit=300)
        collected.extend(apify_items)
        logger.info("Loaded %d items from Apify Shopee dataset.", len(apify_items))

    if apify_tiktok_dataset and settings.apify_api_token:
        apify = ApifyManagedConnector(api_token=settings.apify_api_token)
        apify_tt = await apify.fetch_dataset_items(apify_tiktok_dataset, ProductSource.TIKTOK_SHOP, limit=300)
        collected.extend(apify_tt)
        logger.info("Loaded %d items from Apify TikTok Shop dataset.", len(apify_tt))

    if not collected:
        raise RuntimeError("Catalog sync fetched no products. Check the enabled sources and previous warnings.")

    # 1. Enrich with canonical context taxonomy + batched Gemini Flash tags (only untagged items)
    from app.connectors.context_enrichment import (
        build_contextual_embedding_text,
        compute_product_content_hash,
        enrich_products_with_gemini_batch,
    )

    existing_products = await repo.get_products_by_ids([p.id for p in collected[:500]])
    existing_by_id = {p.id: p for p in existing_products}
    merged_collected: list[Product] = []
    for p in collected:
        prev = existing_by_id.get(p.id)
        curr_hash = compute_product_content_hash(p)
        if prev is not None and prev.attributes.get("content_hash") == curr_hash:
            # Incremental sync: content unchanged -> reuse existing Gemini tags, cutouts & 768d vector!
            preserved_attrs = {**prev.attributes, **p.attributes, "content_hash": curr_hash}
            for keep in (
                "cutout_url",
                "render_as_pair",
                "studio_ready",
                "gemini_context_tagged",
                "occasions",
                "climate",
                "formality_level",
                "subcategory",
            ):
                if keep in prev.attributes:
                    preserved_attrs[keep] = prev.attributes[keep]
            merged_collected.append(
                p.model_copy(
                    update={
                        "attributes": preserved_attrs,
                        "text_embedding": p.text_embedding or prev.text_embedding,
                        "image_embedding": p.image_embedding or prev.image_embedding,
                    }
                )
            )
        else:
            merged_collected.append(p)

    collected = await enrich_products_with_gemini_batch(merged_collected, llm)

    # 2. Compute 768-dim contextual embeddings in parallel only for new/changed products
    if repo.name in {"supabase", "sqlite"} and llm.embedding_backend is not None:
        sem = asyncio.Semaphore(8)
        embed_failed = False

        async def _embed_if_needed(prod: Product) -> Product:
            nonlocal embed_failed
            if prod.text_embedding is not None or embed_failed:
                return prod
            async with sem:
                if embed_failed:
                    return prod
                vec = await llm.embed_text(build_contextual_embedding_text(prod))
                if vec is None:
                    embed_failed = True
                    return prod
                return prod.model_copy(update={"text_embedding": vec})

        collected = list(await asyncio.gather(*(_embed_if_needed(p) for p in collected)))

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
        "--sync-shopee-tiktok",
        action="store_true",
        help="Fetch non-affiliate Shopee & TikTok Shop listings via Serper / Google CSE / Gemini Search Grounding",
    )
    parser.add_argument(
        "--sync-all-public", action="store_true", help="Run all verified non-affiliate public connectors"
    )
    parser.add_argument("--serper-query", action="append", default=[], help="Optional Serper Google Shopping VN query")
    parser.add_argument(
        "--extract-url", action="append", default=[], help="Extract specific local brand URL via Web Agent"
    )
    parser.add_argument("--apify-shopee-dataset", default="", help="Optional Apify Shopee dataset ID")
    parser.add_argument("--apify-tiktok-dataset", default="", help="Optional Apify TikTok Shop dataset ID")
    args = parser.parse_args()

    all_pub = args.sync_all_public
    any_source = (
        all_pub
        or args.sync_tiki
        or args.sync_local_brands
        or args.sync_woocommerce
        or args.sync_yody
        or args.sync_shopee_tiktok
        or bool(args.serper_query)
        or bool(args.extract_url)
        or bool(args.apify_shopee_dataset)
        or bool(args.apify_tiktok_dataset)
    )
    asyncio.run(
        run_sync(
            include_demo=args.include_demo or (not any_source and get_settings().app_env.strip().lower() == "local"),
            sync_tiki=args.sync_tiki or all_pub,
            sync_local_brands=args.sync_local_brands or all_pub,
            sync_woocommerce=args.sync_woocommerce or all_pub,
            sync_yody=args.sync_yody or all_pub,
            sync_shopee_tiktok=args.sync_shopee_tiktok,
            serper_queries=args.serper_query,
            extract_urls=args.extract_url,
            apify_shopee_dataset=args.apify_shopee_dataset,
            apify_tiktok_dataset=args.apify_tiktok_dataset,
        )
    )


if __name__ == "__main__":
    main()
