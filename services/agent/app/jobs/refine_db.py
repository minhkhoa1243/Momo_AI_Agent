from __future__ import annotations

import argparse
import asyncio
import logging
import re
from typing import Any

from app.config import get_settings
from app.connectors.context_enrichment import (
    build_contextual_embedding_text,
    enrich_product_deterministic,
)
from app.connectors.normalizers import classify_fashion_title
from app.providers import build_catalog_repository, build_llm_provider
from app.providers.database import SupabaseCatalogRepo, normalize_vi
from app.schemas.product import Product, ProductSource

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

_NON_FASHION_JUNK_RE = re.compile(
    r"\b(?:"
    r"khan giay|ve sinh giay|xit khu mui|bot giat|nuoc giat|moc treo|"
    r"tui giat|tui hut chan khong|thu cung|cho meo|ao cho cho|ao da cho|"
    r"op lung|cuong luc|cap sac|tai nghe|ban phim|chuot khong day"
    r")\b"
)


def _is_placehold_row(row: dict[str, Any]) -> bool:
    images = row.get("images") or []
    return bool(images) and all("placehold.co" in str(u) for u in images)


def _is_junk_row(row: dict[str, Any]) -> bool:
    price = int(row.get("price") or 0)
    if price <= 0:
        return True
    title_norm = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(row.get('title') or '')).strip()} "
    if _NON_FASHION_JUNK_RE.search(title_norm):
        return True
    return False


def _row_to_product(row: dict[str, Any]) -> Product:
    return Product(
        id=row["id"],
        source=ProductSource(row.get("source") or "local_brand"),
        external_id=str(row.get("external_id") or row["id"]),
        title=row["title"],
        brand=row.get("brand"),
        category=row.get("category") or "tops",
        attributes=dict(row.get("attributes") or {}),
        price=int(row.get("price") or 0),
        original_price=row.get("original_price"),
        currency=row.get("currency") or "VND",
        rating=row.get("rating"),
        rating_count=int(row.get("rating_count") or 0),
        sold_count=int(row.get("sold_count") or 0),
        shop_name=row.get("shop_name") or "",
        shop_badge=row.get("shop_badge"),
        url=row.get("url") or "https://example.invalid",
        images=list(row.get("images") or []),
    )


async def refine_supabase_catalog(
    *,
    purge_placehold: bool = True,
    purge_junk: bool = True,
    dedupe: bool = True,
    fix_categories: bool = True,
    enrich_attributes: bool = True,
    backfill_embeddings: bool = True,
    embed_concurrency: int = 4,
    embed_delay: float = 0.25,
    max_embeddings: int = 0,
    dry_run: bool = False,
) -> dict[str, int]:
    """
    Clean, normalize, enrich, deduplicate, and embed all rows in Supabase `products`.
    """
    settings = get_settings()
    repo = build_catalog_repository(settings)
    llm = build_llm_provider(settings)

    if not isinstance(repo, SupabaseCatalogRepo):
        raise RuntimeError("refine_db requires SupabaseCatalogRepo (set SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY).")

    # 1. Paginate all rows
    all_rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        res = await asyncio.to_thread(
            lambda off=offset: (
                repo._client.table("products")
                .select(
                    "id,source,external_id,title,brand,category,attributes,price,original_price,"
                    "currency,rating,rating_count,sold_count,shop_name,shop_badge,url,images,text_embedding"
                )
                .range(off, off + 499)
                .execute()
            )
        )
        batch = res.data or []
        all_rows.extend(batch)
        if len(batch) < 500:
            break
        offset += 500

    logger.info("Loaded %d rows from Supabase for refinement.", len(all_rows))

    ids_to_delete: list[str] = []
    delete_reasons: dict[str, int] = {"placehold": 0, "junk": 0, "duplicate": 0}
    survivors: list[dict[str, Any]] = []

    for row in all_rows:
        if purge_placehold and _is_placehold_row(row):
            ids_to_delete.append(row["id"])
            delete_reasons["placehold"] += 1
            continue
        if purge_junk and _is_junk_row(row):
            ids_to_delete.append(row["id"])
            delete_reasons["junk"] += 1
            continue
        survivors.append(row)

    # 2. Deduplicate by (source, normalized_title), keeping highest quality row
    if dedupe:
        best_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for row in survivors:
            key = (
                str(row.get("source") or ""),
                re.sub(r"[^a-z0-9]+", " ", normalize_vi(row.get("title") or "")).strip(),
            )
            prev = best_by_key.get(key)
            if prev is None:
                best_by_key[key] = row
                continue
            score_cur = (
                int(row.get("sold_count") or 0),
                int(row.get("rating_count") or 0),
                float(row.get("rating") or 0.0),
                1 if row.get("text_embedding") else 0,
            )
            score_prev = (
                int(prev.get("sold_count") or 0),
                int(prev.get("rating_count") or 0),
                float(prev.get("rating") or 0.0),
                1 if prev.get("text_embedding") else 0,
            )
            if score_cur > score_prev:
                ids_to_delete.append(prev["id"])
                best_by_key[key] = row
            else:
                ids_to_delete.append(row["id"])
            delete_reasons["duplicate"] += 1
        survivors = list(best_by_key.values())

    logger.info(
        "Purge plan: %d rows to delete (placehold=%d, junk=%d, duplicate=%d); %d survivors.",
        len(ids_to_delete),
        delete_reasons["placehold"],
        delete_reasons["junk"],
        delete_reasons["duplicate"],
        len(survivors),
    )

    if ids_to_delete and not dry_run:
        for i in range(0, len(ids_to_delete), 100):
            chunk = ids_to_delete[i : i + 100]
            await asyncio.to_thread(lambda ids=chunk: repo._client.table("products").delete().in_("id", ids).execute())
        logger.info("Deleted %d stale/junk/duplicate rows.", len(ids_to_delete))

    # 3. Fix category mismatches + enrich attributes on all survivors
    cat_fixed = 0
    attrs_updated = 0
    needs_embedding: list[Product] = []

    for row in survivors:
        prod = _row_to_product(row)
        orig_attrs = dict(prod.attributes)
        updates: dict[str, Any] = {}

        if fix_categories:
            inferred = classify_fashion_title(prod.title)
            if inferred and inferred != prod.category:
                prod = prod.model_copy(update={"category": inferred})
                updates["category"] = inferred
                cat_fixed += 1

        if enrich_attributes:
            enriched = enrich_product_deterministic(prod)
            if enriched.attributes != orig_attrs:
                prod = enriched
                updates["attributes"] = enriched.attributes
                attrs_updated += 1

        if updates and not dry_run:
            await asyncio.to_thread(
                lambda pid=prod.id, upd=updates: repo._client.table("products").update(upd).eq("id", pid).execute()
            )

        if backfill_embeddings and not row.get("text_embedding"):
            needs_embedding.append(prod)

    logger.info(
        "Refinement updates: category_fixed=%d, attributes_enriched=%d, missing_embeddings=%d.",
        cat_fixed,
        attrs_updated,
        len(needs_embedding),
    )

    # 4. Backfill missing 768d contextual embeddings (batched 50/request via Gemini when available!)
    embedded_count = 0
    embed_failed = 0
    if backfill_embeddings and needs_embedding and not dry_run:
        if llm.embedding_backend is None:
            logger.warning("Skipping embedding backfill: no embedding backend configured.")
        else:
            target_list = needs_embedding[:max_embeddings] if max_embeddings > 0 else needs_embedding
            # Unwrap GeminiProvider if wrapped in EmbeddingOverrideProvider / FallbackCloudLLMRouter
            gemini_emb = None
            for cand in (
                llm,
                getattr(llm, "embedder", None),
                getattr(llm, "fallback", None),
                getattr(llm, "primary", None),
                getattr(llm, "cloud", None),
            ):
                if cand is not None and getattr(cand, "name", "") == "gemini" and hasattr(cand, "_client"):
                    gemini_emb = cand
                    break

            if gemini_emb is not None:
                from google.genai import types

                batch_sz = 50
                for i in range(0, len(target_list), batch_sz):
                    chunk = target_list[i : i + batch_sz]
                    texts = [build_contextual_embedding_text(p) for p in chunk]
                    vecs: list[list[float]] | None = None
                    for attempt in range(3):
                        try:
                            resp = await asyncio.to_thread(
                                lambda t=texts: gemini_emb._client.models.embed_content(
                                    model=gemini_emb._embedding_model,
                                    contents=t,
                                    config=types.EmbedContentConfig(
                                        output_dimensionality=gemini_emb._embedding_dimensions
                                    ),
                                )
                            )
                            embs = getattr(resp, "embeddings", None) or []
                            if len(embs) == len(chunk):
                                vecs = [list(e.values) for e in embs]
                                break
                        except Exception as exc:
                            msg = str(exc)
                            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                                wait_s = 22.0 * (attempt + 1)
                                logger.warning("Batch embed 429 rate-limit; sleeping %.0fs before retry...", wait_s)
                                await asyncio.sleep(wait_s)
                                continue
                            logger.warning("Batch embed failed: %s", exc)
                            break

                    if not vecs:
                        embed_failed += len(chunk)
                        logger.error("Batch %d..%d failed; stopping early.", i, i + len(chunk))
                        break

                    # Parallel PATCH updates to Supabase
                    sem = asyncio.Semaphore(8)

                    async def _patch_vec(pid: str, v: list[float], limiter: asyncio.Semaphore = sem) -> None:
                        async with limiter:
                            await asyncio.to_thread(
                                lambda prod_id=pid, vec=v: (
                                    repo._client.table("products")
                                    .update({"text_embedding": vec})
                                    .eq("id", prod_id)
                                    .execute()
                                )
                            )

                    await asyncio.gather(*(_patch_vec(p.id, v) for p, v in zip(chunk, vecs, strict=True)))
                    embedded_count += len(chunk)
                    logger.info(
                        "Batch embedding progress: %d/%d updated (failed=%d)",
                        embedded_count,
                        len(target_list),
                        embed_failed,
                    )
                    if embed_delay > 0:
                        await asyncio.sleep(max(embed_delay, 0.5))
            else:
                sem = asyncio.Semaphore(max(1, embed_concurrency))
                stop_flag = False

                async def _embed_one(prod: Product) -> None:
                    nonlocal embedded_count, embed_failed, stop_flag
                    if stop_flag:
                        return
                    async with sem:
                        if stop_flag:
                            return
                        vec = await llm.embed_text(build_contextual_embedding_text(prod))
                        if vec is None:
                            embed_failed += 1
                            if embed_failed >= 10 and embedded_count == 0:
                                stop_flag = True
                            return
                        await asyncio.to_thread(
                            lambda pid=prod.id, v=vec: (
                                repo._client.table("products").update({"text_embedding": v}).eq("id", pid).execute()
                            )
                        )
                        embedded_count += 1
                        if embed_delay > 0:
                            await asyncio.sleep(embed_delay)

                for i in range(0, len(target_list), 50):
                    batch = target_list[i : i + 50]
                    await asyncio.gather(*(_embed_one(p) for p in batch))
                    logger.info(
                        "Embedding progress: %d/%d updated (failed=%d)",
                        embedded_count,
                        len(target_list),
                        embed_failed,
                    )
                    if stop_flag:
                        logger.error("Stopped embedding backfill early due to repeated provider failures.")
                        break

    final_count = len(survivors) if dry_run else await repo.count_products()
    summary = {
        "initial_rows": len(all_rows),
        "deleted_placehold": delete_reasons["placehold"],
        "deleted_junk": delete_reasons["junk"],
        "deleted_duplicate": delete_reasons["duplicate"],
        "category_fixed": cat_fixed,
        "attributes_enriched": attrs_updated,
        "embeddings_backfilled": embedded_count,
        "embeddings_failed": embed_failed,
        "final_rows": final_count,
    }
    logger.info("DB refinement complete: %s", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean, enrich, deduplicate & embed Supabase catalog DB.")
    parser.add_argument("--dry-run", action="store_true", help="Inspect planned changes without mutating Supabase")
    parser.add_argument("--skip-embeddings", action="store_true", help="Skip backfilling NULL text_embedding rows")
    parser.add_argument("--max-embeddings", type=int, default=0, help="Cap number of embeddings per run (0 = all)")
    parser.add_argument("--embed-concurrency", type=int, default=4, help="Parallel embedding requests (default: 4)")
    parser.add_argument("--embed-delay", type=float, default=0.25, help="Delay per embedding call in seconds")
    args = parser.parse_args()

    asyncio.run(
        refine_supabase_catalog(
            backfill_embeddings=not args.skip_embeddings,
            max_embeddings=args.max_embeddings,
            embed_concurrency=args.embed_concurrency,
            embed_delay=args.embed_delay,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    main()
