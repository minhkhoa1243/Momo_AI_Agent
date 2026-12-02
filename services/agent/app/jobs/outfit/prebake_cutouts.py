"""Batch pre-bake v4 Style Studio cutouts for real catalog products (Supabase or local SQLite).

Usage:
    cd services/agent
    uv run python -m app.jobs.outfit.prebake_cutouts --limit 200 --concurrency 6
    uv run python -m app.jobs.outfit.prebake_cutouts --limit 100 --use-ai
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from app.config import get_settings
from app.connectors.gemini_db import is_placeholder_product
from app.container import build_container
from app.outfit.config import get_settings as get_outfit_settings
from app.outfit.deps import build_container as build_outfit_container
from app.outfit.product_cutout import is_current_cutout_url
from app.schemas.product import Product

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("outfit.prebake_cutouts")

_STUDIO_CATEGORIES = ("tops", "bottoms", "shoes", "outerwear", "dresses", "bags", "accessories")


async def run_prebake(
    *,
    limit: int = 200,
    concurrency: int = 6,
    use_ai: bool = False,
    force: bool = False,
    categories: tuple[str, ...] = _STUDIO_CATEGORIES,
) -> dict[str, int]:
    b_cfg = get_settings()
    b_container = build_container(b_cfg)
    o_container = build_outfit_container(get_outfit_settings(), b_container=b_container)
    repo = b_container.repo
    svc = o_container.product_cutout

    candidates: list[Product] = []
    seen_ids: set[str] = set()

    if hasattr(repo, "_client"):
        # Paginate all rows from Supabase, prioritizing existing & best-selling items first
        from app.jobs.refine_db import _row_to_product

        offset = 0
        cat_set = set(categories)
        while len(candidates) < limit:
            res = await asyncio.to_thread(
                lambda off=offset: (
                    repo._client.table("products")
                    .select(
                        "id,source,external_id,title,brand,category,attributes,price,original_price,"
                        "currency,rating,rating_count,sold_count,shop_name,shop_badge,url,images"
                    )
                    .order("sold_count", desc=True)
                    .order("fetched_at", desc=False)
                    .range(off, off + 499)
                    .execute()
                )
            )
            batch = res.data or []
            if not batch:
                break
            for row in batch:
                if row.get("category") not in cat_set:
                    continue
                prod = _row_to_product(row)
                if prod.id in seen_ids or is_placeholder_product(prod):
                    continue
                attrs = prod.attributes or {}
                if not force:
                    if is_current_cutout_url(attrs.get("cutout_url")):
                        continue
                    if attrs.get("cutout_version") == "v4" and attrs.get("studio_ready") is False:
                        continue
                seen_ids.add(prod.id)
                candidates.append(prod)
                if len(candidates) >= limit:
                    break
            if len(batch) < 500:
                break
            offset += 500
    else:
        per_cat = max(10, (limit // max(1, len(categories))) + 10)
        for cat in categories:
            rows = await repo.query_structured(category=cat, sort_by="sold_desc", limit=per_cat)
            for prod in rows:
                if prod.id in seen_ids or is_placeholder_product(prod):
                    continue
                attrs = prod.attributes or {}
                if not force:
                    if is_current_cutout_url(attrs.get("cutout_url")):
                        continue
                    if attrs.get("cutout_version") == "v4" and attrs.get("studio_ready") is False:
                        continue
                seen_ids.add(prod.id)
                candidates.append(prod)
                if len(candidates) >= limit:
                    break
            if len(candidates) >= limit:
                break

    logger.info("Found %d unchecked products to scan for Style Studio.", len(candidates))
    stats = {"processed": 0, "ok": 0, "rejected": 0, "failed": 0}
    sem = asyncio.Semaphore(max(1, min(concurrency, 12)))
    db_lock = asyncio.Lock()

    async def _process(prod: Product) -> None:
        async with sem:
            stats["processed"] += 1
            if not prod.images:
                stats["rejected"] += 1
                return
            try:
                outcome = await asyncio.wait_for(
                    svc.run_smart(
                        prod.images[0],
                        candidate_urls=prod.images[1:4],
                        slot=prod.category,
                        title=prod.title,
                        product_id=None,
                        fast_only=not use_ai,
                    ),
                    timeout=25.0 if use_ai else 18.0,
                )
                async with db_lock:
                    if outcome.image_url:
                        await svc._persist_product_cutout(
                            prod.id,
                            outcome.image_url,
                            outcome.render_as_pair,
                            studio_ready=True,
                        )
                        stats["ok"] += 1
                    else:
                        await svc._persist_product_cutout(prod.id, None, None, studio_ready=False)
                        stats["rejected"] += 1
            except Exception as exc:
                logger.debug("Pre-bake failed for %s: %s", prod.id, exc)
                stats["failed"] += 1
            if stats["processed"] % 100 == 0:
                logger.info("Pre-bake progress: %s / %d", stats, len(candidates))

    await asyncio.gather(*(_process(p) for p in candidates))
    logger.info("Pre-bake complete: %s", stats)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-bake v4 Style Studio cutouts for catalog products")
    parser.add_argument("--limit", type=int, default=200, help="Max products to process")
    parser.add_argument("--concurrency", type=int, default=6, help="Concurrent cutout workers")
    parser.add_argument("--use-ai", action="store_true", help="Enable Gemini Vision + Image isolation for model photos")
    parser.add_argument("--force", action="store_true", help="Re-process products already checked in v4")
    args = parser.parse_args()

    asyncio.run(
        run_prebake(
            limit=args.limit,
            concurrency=args.concurrency,
            use_ai=args.use_ai,
            force=args.force,
        )
    )


if __name__ == "__main__":
    main()
