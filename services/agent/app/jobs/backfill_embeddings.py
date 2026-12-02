from __future__ import annotations

import argparse
import asyncio
import logging
import time

from app.config import get_settings
from app.providers import build_catalog_repository, build_llm_provider
from app.providers.database import SupabaseCatalogRepo

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def backfill_supabase_embeddings(
    *,
    batch_size: int = 40,
    delay_between_items: float = 0.65,
    delay_between_batches: float = 5.0,
    max_batches: int = 0,
) -> dict[str, int]:
    """
    Resumable, rate-limit-safe recursive backfill for Supabase `products.text_embedding`.
    Repeatedly fetches rows where `text_embedding IS NULL`, computes 768d embeddings using
    the configured EMBEDDING_PROVIDER (default: Gemini/OpenAI), and updates each batch
    immediately until no NULL rows remain (or `max_batches` is reached).
    """
    settings = get_settings()
    repo = build_catalog_repository(settings)
    llm = build_llm_provider(settings)

    if not isinstance(repo, SupabaseCatalogRepo):
        logger.error("Backfill requires SupabaseCatalogRepo (set SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY).")
        return {"updated": 0, "skipped": 0, "batches": 0}
    if llm.embedding_backend is None:
        logger.error("No embedding backend configured (check GEMINI_API_KEY / OPENAI_API_KEY / EMBEDDING_PROVIDER).")
        return {"updated": 0, "skipped": 0, "batches": 0}

    updated = 0
    skipped = 0
    batches = 0
    backoff = delay_between_batches

    while True:
        if max_batches > 0 and batches >= max_batches:
            logger.info("Reached max_batches=%d; stopping cleanly (run again to continue).", max_batches)
            break

        def _fetch_missing():
            return (
                repo._client.table("products")
                .select("id,title,brand,category,attributes")
                .is_("text_embedding", "null")
                .order("sold_count", desc=True)
                .limit(batch_size)
                .execute()
            )

        res = await asyncio.to_thread(_fetch_missing)
        rows = res.data or []
        if not rows:
            logger.info("All Supabase products have text_embedding populated!")
            break

        batches += 1
        t0 = time.perf_counter()
        batch_ok = 0
        consecutive_failures = 0

        from app.connectors.context_enrichment import build_contextual_embedding_text
        from app.schemas.product import Product, ProductSource

        for row in rows:
            attrs = row.get("attributes") or {}
            try:
                prod = Product(
                    id=row["id"],
                    source=ProductSource(row.get("source") or "local_brand"),
                    external_id=str(row.get("external_id") or row["id"]),
                    title=row["title"],
                    brand=row.get("brand"),
                    category=row["category"],
                    attributes=attrs,
                    price=int(row.get("price") or 100000),
                    url=row.get("url") or "https://example.invalid",
                )
                text = build_contextual_embedding_text(prod)
            except Exception:
                attr_bits = " ".join(str(v) for v in attrs.values() if v and not isinstance(v, (list, dict)))
                text = f"{row['title']} {row.get('brand') or ''} {row['category']} {attr_bits}".strip()
            vec = await llm.embed_text(text)
            if vec is None:
                consecutive_failures += 1
                skipped += 1
                if consecutive_failures >= 3:
                    logger.warning(
                        "Hit 3 consecutive embedding failures (likely rate limit); backing off %.1fs.", backoff
                    )
                    await asyncio.sleep(backoff)
                    backoff = min(65.0, backoff * 2.0)
                    break
                continue

            consecutive_failures = 0
            backoff = delay_between_batches

            def _update_row(pid: str = row["id"], embedding: list[float] = vec):
                return repo._client.table("products").update({"text_embedding": embedding}).eq("id", pid).execute()

            await asyncio.to_thread(_update_row)
            updated += 1
            batch_ok += 1
            if delay_between_items > 0:
                await asyncio.sleep(delay_between_items)

        elapsed = time.perf_counter() - t0
        logger.info(
            "Batch #%d done: updated=%d/%d in %.1fs (total_updated=%d, skipped=%d)",
            batches,
            batch_ok,
            len(rows),
            elapsed,
            updated,
            skipped,
        )
        if batch_ok == 0:
            logger.warning("Zero rows updated in batch #%d; pausing %.1fs before retry.", batches, backoff)
            await asyncio.sleep(backoff)
            if backoff >= 65.0:
                logger.error("Stopping backfill after repeated rate-limit failures; re-run later to resume.")
                break
        elif delay_between_batches > 0:
            await asyncio.sleep(delay_between_batches)

    return {"updated": updated, "skipped": skipped, "batches": batches}


def main() -> None:
    parser = argparse.ArgumentParser(description="Recursively backfill NULL text_embedding rows in Supabase.")
    parser.add_argument("--batch-size", type=int, default=40, help="Rows fetched per recursive batch (default: 40)")
    parser.add_argument(
        "--delay-item", type=float, default=0.65, help="Seconds between embedding calls (default: 0.65s ~ 90 req/min)"
    )
    parser.add_argument("--delay-batch", type=float, default=5.0, help="Seconds between batches (default: 5.0s)")
    parser.add_argument("--max-batches", type=int, default=0, help="Stop after N batches (0 = run until 0 NULL rows)")
    args = parser.parse_args()

    asyncio.run(
        backfill_supabase_embeddings(
            batch_size=args.batch_size,
            delay_between_items=args.delay_item,
            delay_between_batches=args.delay_batch,
            max_batches=args.max_batches,
        )
    )


if __name__ == "__main__":
    main()
