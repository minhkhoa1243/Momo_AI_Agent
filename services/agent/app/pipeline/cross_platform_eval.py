from __future__ import annotations

from collections import defaultdict
from statistics import median
from typing import Any

from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import BAYESIAN_C, BAYESIAN_M
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductCard

_SOURCE_LABELS = {
    "shopee": "Shopee",
    "tiktok_shop": "TikTok Shop",
    "lazada": "Lazada",
    "tiki": "Tiki",
    "local_brand": "Official / Local Brand",
}


def _bayesian_rating(rating: float | None, count: int) -> float | None:
    if rating is None:
        return None
    n = max(0, count)
    return round(((BAYESIAN_C * BAYESIAN_M) + (rating * n)) / (BAYESIAN_C + n), 2)


def evaluate_cross_platform_offers(
    products: list[Product],
    cards: list[ProductCard] | None = None,
    intent: ParsedIntent | None = None,
) -> dict[str, Any]:
    """
    Evaluate products dynamically across platforms (Shopee, TikTok Shop, Lazada, Tiki, Local Brands):
    - Platform diversity & count per platform
    - Price landscape (min / median / max) & cross-platform exact/similar price-compare savings
    - Verified ratings, Bayesian weighted rating, review volume, sold counts, and observed review highlights
    Strictly grounded in observed product metadata — never fabricates ratings, reviews, or prices.
    """
    valid = [p for p in products if p.price > 0 and (p.currency or "VND").upper() == "VND"]
    if not valid:
        return {
            "total_evaluated": 0,
            "platforms": {},
            "price_range": None,
            "best_rated": None,
            "best_value": None,
            "most_popular": None,
            "cross_platform_matches": [],
            "review_highlights": [],
            "summary": "No verified offers available to evaluate.",
        }

    by_platform: dict[str, list[Product]] = defaultdict(list)
    for p in valid:
        by_platform[p.source.value].append(p)

    platforms_summary: dict[str, dict[str, Any]] = {}
    for src, items in sorted(by_platform.items()):
        prices = [it.price for it in items]
        rated = [it for it in items if it.rating is not None]
        avg_rating = round(sum(float(it.rating) for it in rated) / len(rated), 2) if rated else None
        total_reviews = sum(it.rating_count for it in items)
        total_sold = sum(it.sold_count for it in items)
        platforms_summary[src] = {
            "label": _SOURCE_LABELS.get(src, src),
            "count": len(items),
            "min_price": min(prices),
            "max_price": max(prices),
            "avg_rating": avg_rating,
            "total_reviews": total_reviews,
            "total_sold": total_sold,
        }

    all_prices = [p.price for p in valid]
    price_range = {
        "min_vnd": min(all_prices),
        "median_vnd": int(round(median(all_prices))),
        "max_vnd": max(all_prices),
    }

    rated_items = [
        (p, _bayesian_rating(p.rating, p.rating_count) or 0.0)
        for p in valid
        if p.rating is not None
    ]
    best_rated = None
    if rated_items:
        top_p, top_bayes = max(rated_items, key=lambda x: (x[1], x[0].rating_count, x[0].sold_count))
        best_rated = {
            "id": top_p.id,
            "title": top_p.title,
            "source": top_p.source.value,
            "price": top_p.price,
            "rating": top_p.rating,
            "rating_count": top_p.rating_count,
            "bayesian_rating": top_bayes,
        }

    cheapest_p = min(valid, key=lambda p: (p.price, -(p.rating or 0.0)))
    best_value = {
        "id": cheapest_p.id,
        "title": cheapest_p.title,
        "source": cheapest_p.source.value,
        "price": cheapest_p.price,
        "rating": cheapest_p.rating,
    }

    popular_items = [p for p in valid if p.sold_count > 0 or p.rating_count > 0]
    most_popular = None
    if popular_items:
        pop_p = max(popular_items, key=lambda p: (p.sold_count, p.rating_count, p.rating or 0.0))
        most_popular = {
            "id": pop_p.id,
            "title": pop_p.title,
            "source": pop_p.source.value,
            "price": pop_p.price,
            "sold_count": pop_p.sold_count,
            "rating": pop_p.rating,
            "rating_count": pop_p.rating_count,
        }

    # Cross-platform price comparisons if cards are provided
    cross_matches: list[dict[str, Any]] = []
    if cards and len(cards) >= 2:
        grouped_cards, _ = group_and_compare_prices(list(cards))
        for c in grouped_cards:
            if c.other_offers:
                offer_sources = sorted({c.source.value, *(o.source.value for o in c.other_offers)})
                all_offer_prices = [c.price, *(o.price for o in c.other_offers)]
                cross_matches.append(
                    {
                        "id": c.id,
                        "title": c.title,
                        "platforms": offer_sources,
                        "min_price": min(all_offer_prices),
                        "max_price": max(all_offer_prices),
                        "savings_vnd": max(all_offer_prices) - min(all_offer_prices),
                        "summary": c.price_comparison_summary,
                    }
                )

    review_highlights: list[dict[str, Any]] = []
    for p in valid:
        raw_hl = p.attributes.get("review_highlights")
        if isinstance(raw_hl, list):
            clean_hl = [str(x).strip() for x in raw_hl if str(x).strip()][:3]
            if clean_hl:
                review_highlights.append(
                    {
                        "id": p.id,
                        "title": p.title,
                        "source": p.source.value,
                        "rating": p.rating,
                        "rating_count": p.rating_count,
                        "highlights": clean_hl,
                    }
                )

    platform_bits = [
        f"{info['label']} ({info['count']} offers, {info['min_price']:,}đ–{info['max_price']:,}đ"
        + (f", avg {info['avg_rating']}★/{info['total_reviews']} reviews" if info["avg_rating"] else "")
        + ")"
        for info in platforms_summary.values()
    ]
    summary_lines = [
        f"Evaluated {len(valid)} verified offers across {len(platforms_summary)} platform(s): "
        + "; ".join(platform_bits)
        + "."
    ]
    if best_rated:
        summary_lines.append(
            f"Top rated (Bayesian {best_rated['bayesian_rating']}★): [{best_rated['id']}] {best_rated['title']} "
            f"({best_rated['rating']}★, {best_rated['rating_count']} reviews, {best_rated['price']:,}đ on {best_rated['source']})."
        )
    if most_popular:
        summary_lines.append(
            f"Most popular: [{most_popular['id']}] {most_popular['title']} "
            f"(sold {most_popular['sold_count']:,}, {most_popular['price']:,}đ on {most_popular['source']})."
        )
    if cross_matches:
        cm = cross_matches[0]
        summary_lines.append(
            f"Cross-platform price comparison: {cm['title']} available on {', '.join(cm['platforms'])} "
            f"({cm['min_price']:,}đ–{cm['max_price']:,}đ, save up to {cm['savings_vnd']:,}đ)."
        )
    if review_highlights:
        hl_lines = [
            f"- [{h['id']}] ({h['source']}): " + " | ".join(h["highlights"])
            for h in review_highlights[:4]
        ]
        summary_lines.append("Observed review highlights:\n" + "\n".join(hl_lines))

    return {
        "total_evaluated": len(valid),
        "platforms": platforms_summary,
        "price_range": price_range,
        "best_rated": best_rated,
        "best_value": best_value,
        "most_popular": most_popular,
        "cross_platform_matches": cross_matches[:5],
        "review_highlights": review_highlights[:6],
        "summary": "\n".join(summary_lines),
    }
