from __future__ import annotations

import hashlib
import re

from app.outfit.providers.embedding import cosine
from app.providers.database import normalize_vi
from app.schemas.product import MatchType, PriceComparisonOffer, ProductCard, ProductGroup, ProductSource

SOURCE_LABELS: dict[ProductSource, str] = {
    ProductSource.SHOPEE: "Shopee",
    ProductSource.LAZADA: "Lazada",
    ProductSource.TIKI: "Tiki",
    ProductSource.TIKTOK_SHOP: "TikTok Shop",
    ProductSource.LOCAL_BRAND: "Local Brand",
}

NOISE_TOKENS = {"chinh", "hang", "cao", "cap", "moi", "2026", "2025", "dep", "gia", "re", "official", "store"}


def _format_vnd(amount: int) -> str:
    return f"{amount:,}đ".replace(",", ".")


def _title_tokens(title: str) -> set[str]:
    norm = normalize_vi(title)
    tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if len(t) >= 2 and t not in NOISE_TOKENS]
    return set(tokens)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def group_and_compare_prices(
    cards: list[ProductCard],
    exact_threshold: float = 0.55,
    similar_threshold: float = 0.50,
    image_embeddings: dict[str, list[float]] | None = None,
    image_exact_threshold: float = 0.90,
    image_similar_threshold: float = 0.92,
) -> tuple[list[ProductCard], list[ProductGroup]]:
    """
    B10 + C5: Cross-marketplace Price Comparison Grouping (Overview §3.4).
    - Branded products with same brand + (high title Jaccard >= 0.55 OR moderate Jaccard >= 0.35 +
      Role C image cosine >= 0.90) across DIFFERENT marketplaces -> exact_product
      ("Từ 419.000đ ở Tiki · 429.000đ ở Shopee · 1 nơi khác").
    - Unbranded items are NEVER falsely claimed identical; if closely overlapping across platforms
      (by title Jaccard or visual image cosine), they are tagged 'similar_style' ("Mẫu tương tự").
    """
    used_indices: set[int] = set()
    grouped_cards: list[ProductCard] = []
    created_groups: list[ProductGroup] = []

    tokens_cache = [_title_tokens(c.title) for c in cards]
    emb_map = image_embeddings or {}

    for i, primary in enumerate(cards):
        if i in used_indices:
            continue
        used_indices.add(i)

        cluster: list[ProductCard] = [primary]
        seen_sources = {primary.source}
        has_brand = bool(primary.brand and primary.brand.strip())
        primary_brand = normalize_vi(primary.brand or "")
        primary_emb = emb_map.get(primary.id)
        best_sim = 1.0

        for j in range(i + 1, len(cards)):
            if j in used_indices:
                continue
            cand = cards[j]
            if cand.source in seen_sources:
                continue
            if cand.category != primary.category:
                continue

            text_sim = _jaccard(tokens_cache[i], tokens_cache[j])
            cand_emb = emb_map.get(cand.id)
            img_sim = cosine(primary_emb, cand_emb) if (primary_emb and cand_emb) else 0.0
            cand_brand = normalize_vi(cand.brand or "")

            exact_match = (
                has_brand
                and cand_brand == primary_brand
                and (text_sim >= exact_threshold or (text_sim >= 0.10 and img_sim >= image_exact_threshold))
            )
            similar_match = (
                not has_brand
                and not cand_brand
                and (text_sim >= similar_threshold or (text_sim >= 0.15 and img_sim >= image_similar_threshold))
            )

            if exact_match:
                cluster.append(cand)
                seen_sources.add(cand.source)
                used_indices.add(j)
                combined = max(text_sim, 0.5 * text_sim + 0.5 * img_sim)
                best_sim = min(best_sim, combined)
            elif similar_match:
                cluster.append(cand)
                seen_sources.add(cand.source)
                used_indices.add(j)
                combined = max(text_sim, 0.5 * text_sim + 0.5 * img_sim)
                best_sim = min(best_sim, combined)

        if len(cluster) == 1:
            grouped_cards.append(primary)
            continue

        # Sort offers from lowest price to highest
        cluster_sorted = sorted(cluster, key=lambda c: c.price)
        cheapest = cluster_sorted[0]
        match_type = MatchType.EXACT_PRODUCT if has_brand else MatchType.SIMILAR_STYLE

        group_seed = f"{primary.brand or 'unbranded'}:{'|'.join(sorted(c.id for c in cluster_sorted))}"
        group_id = f"grp_{hashlib.sha1(group_seed.encode('utf-8')).hexdigest()[:10]}"

        offers = [
            PriceComparisonOffer(
                product_id=c.id,
                source=c.source,
                price=c.price,
                url=c.affiliate_url or c.url,
                shop_name=c.shop_name,
                shop_badge=c.shop_badge,
            )
            for c in cluster_sorted
        ]

        # Format Overview §3.4 summary text
        top_two = [f"{_format_vnd(o.price)} ở {SOURCE_LABELS[o.source]}" for o in offers[:2]]
        extra = len(offers) - 2
        if match_type == MatchType.EXACT_PRODUCT:
            summary = f"Từ {' · '.join(top_two)}" + (f" · {extra} nơi khác" if extra > 0 else "")
        else:
            summary = f"Mẫu tương tự: {' · '.join(top_two)}"

        updated_primary = primary.model_copy(
            update={
                "price_group_id": group_id,
                "match_type": match_type,
                "price_comparison_summary": summary,
                "other_offers": offers,
            }
        )
        grouped_cards.append(updated_primary)
        created_groups.append(
            ProductGroup(
                id=group_id,
                canonical_title=cheapest.title,
                brand=primary.brand,
                match_type=match_type,
                product_ids=[c.id for c in cluster_sorted],
                match_confidence=round(min(0.99, best_sim + (0.25 if has_brand else 0.0)), 3),
                min_price=cheapest.price,
            )
        )

    return grouped_cards, created_groups
