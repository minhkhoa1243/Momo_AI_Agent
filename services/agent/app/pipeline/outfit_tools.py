from __future__ import annotations

import itertools
import uuid
from typing import Any

from app.connectors.gemini_db import is_placeholder_product, is_unrequested_intimate_or_swim
from app.connectors.normalizers import (
    infer_gender,
    normalize_color,
    normalize_product_images,
    normalize_style,
)
from app.outfit.rules import score_combo as role_c_score_combo
from app.outfit.schemas import Occasion
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine, cover_product_sources
from app.providers.database import normalize_vi
from app.schemas.intent import ParsedIntent
from app.schemas.outfit import (
    ComposeOutfitsRequest,
    ComposeOutfitsResponse,
    FindAlternativesRequest,
    FindAlternativesResponse,
    OutfitCandidate,
    OutfitCombo,
    OutfitItemSpec,
)

_CANONICAL_SLOTS = frozenset({"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"})

_COMPLEMENTARY_SLOTS: dict[str, list[str]] = {
    "tops": ["bottoms", "shoes"],
    "bottoms": ["tops", "shoes"],
    "outerwear": ["tops", "bottoms", "shoes"],
    "dresses": ["shoes", "bags"],
    "shoes": ["tops", "bottoms"],
    "bags": ["tops", "bottoms", "shoes"],
    "accessories": ["tops", "bottoms", "shoes"],
}


def complementary_slots_for(category: str | None) -> list[str]:
    """Return the natural garment slots needed to build a complete outfit around a given anchor category."""
    if not category:
        return ["tops", "bottoms", "shoes"]
    return list(_COMPLEMENTARY_SLOTS.get(category.strip().lower(), ["tops", "bottoms", "shoes"]))


def _resolve_item_gender(title: str, explicit_gender: str | None) -> str:
    title_g = infer_gender(title, default="unisex")
    if title_g in {"male", "female"}:
        return title_g
    g = (explicit_gender or "unisex").strip().lower()
    return g if g in {"male", "female"} else "unisex"


def _outfit_gender_coherent(items: list[OutfitItemSpec]) -> bool:
    genders = {
        g for it in items if (g := _resolve_item_gender(it.title, it.gender)) in {"male", "female"}
    }
    return len(genders) <= 1

_OCCASION_MAP: dict[str, Occasion] = {
    "work": "work",
    "office": "work",
    "di lam": "work",
    "cong so": "work",
    "casual": "casual",
    "di choi": "casual",
    "date": "date",
    "hen ho": "date",
    "party": "party",
    "du tiec": "party",
    "dam cuoi": "party",
    "sport": "sport",
    "the thao": "sport",
}


def _map_occasion(raw: str | None) -> Occasion | None:
    if not raw:
        return None
    return _OCCASION_MAP.get(normalize_vi(raw))


def compute_color_harmony(
    colors: list[str | None],
    styles: list[str | None] | None = None,
    occasion: str | None = None,
) -> tuple[float, str]:
    """Delegate outfit rule scoring to Role C's canonical `app.outfit.rules.score_combo` (Review #7)."""
    norm_colors = [normalize_color(c) for c in colors]
    norm_styles = [normalize_style(s) if s else None for s in (styles or [None] * len(colors))]
    breakdown, reason = role_c_score_combo(norm_colors, norm_styles, _map_occasion(occasion))
    return breakdown.total, reason


class OutfitToolsService:
    """B11 (with C): find_alternatives & compose_outfits tools (Overview §4.1 & §9)."""

    def __init__(self, search_engine: ParallelSearchEngine, ranking_engine: RankingEngine):
        self._search = search_engine
        self._ranking = ranking_engine

    async def find_alternatives(self, req: FindAlternativesRequest) -> FindAlternativesResponse:
        candidates: list[OutfitCandidate] = []

        # 1. Check user's personal wardrobe first (Overview §4.1)
        if req.prefer_wardrobe and req.wardrobe_items:
            for item in req.wardrobe_items:
                if item.slot.lower() == req.slot.lower():
                    candidates.append(
                        OutfitCandidate(
                            origin="wardrobe",
                            slot=item.slot,
                            title=item.title or f"Đồ trong tủ ({item.slot})",
                            color=item.color,
                            style=item.style,
                            price=0,
                            image_url=item.image_url,
                            wardrobe_id=item.wardrobe_id or f"w_{uuid.uuid4().hex[:8]}",
                        )
                    )

        # 2. Reuse search + ranking pipeline for marketplace candidates (fast DB catalog lookup;
        # never pass raw English slot names like "tops"/"bottoms" as Vietnamese keywords!)
        color = req.target_attributes.get("color")
        style = req.target_attributes.get("style")
        raw_kw = str(req.target_attributes.get("keyword") or "").strip()
        specific_kw = raw_kw if (raw_kw and raw_kw.lower() not in _CANONICAL_SLOTS) else ""

        async def _query_slot(*, use_color: bool, use_style: bool, use_budget: bool) -> list[Any]:
            c_val = color if use_color else None
            s_val = style if use_style else None
            intent = ParsedIntent(
                raw_query=" ".join(p for p in (specific_kw, c_val, s_val) if p).strip(),
                category=req.slot,
                keywords_vi=[specific_kw] if specific_kw else [],
                gender=req.gender,
                color=c_val,
                style=s_val,
                occasion=req.occasion if use_style else None,
                forbid_multipack=True,
                require_studio_ready=True,
                price_max=req.budget_max if use_budget else None,
            )
            search_res = await self._search.search(intent, limit_per_source=40, all_sources=False)
            filtered_prods = [
                p for p in search_res.products if not is_unrequested_intimate_or_swim(p.title, intent.raw_query)
            ]
            # Prefer real non-placeholder images whenever real products are present (keep demo fallback in SQLite tests)
            real_prods = [p for p in filtered_prods if not is_placeholder_product(p)]
            if real_prods:
                filtered_prods = real_prods
            return self._ranking.rank(filtered_prods, intent, relevance_threshold=0.25)

        ranked = await _query_slot(use_color=True, use_style=True, use_budget=True)
        if not ranked and (color or style or req.occasion):
            ranked = await _query_slot(use_color=False, use_style=False, use_budget=True)
        if not ranked and req.budget_max is not None:
            ranked = await _query_slot(use_color=False, use_style=False, use_budget=False)

        remaining_slots = max(0, req.limit - len(candidates))
        diversified = cover_product_sources(ranked, remaining_slots) if remaining_slots else []
        for card in diversified:
            imgs = normalize_product_images(card.images)
            candidates.append(
                OutfitCandidate(
                    origin="marketplace",
                    slot=req.slot,
                    title=card.title,
                    color=card.attributes.get("color"),
                    style=card.attributes.get("style"),
                    price=card.price,
                    image_url=imgs[0] if imgs else None,
                    buy_url=card.affiliate_url or card.url,
                    source=card.source.value,
                    product=card.model_copy(update={"images": imgs}),
                )
            )

        return FindAlternativesResponse(slot=req.slot, candidates=candidates)

    def compose_outfits(self, req: ComposeOutfitsRequest) -> ComposeOutfitsResponse:
        slot_names = list(req.candidate_slots.keys())
        slot_lists = [req.candidate_slots[s][:5] for s in slot_names if req.candidate_slots[s]]
        if not slot_lists:
            return ComposeOutfitsResponse(combos=[])

        in_budget_combos: list[tuple[float, OutfitCombo]] = []
        over_budget_combos: list[tuple[float, OutfitCombo]] = []
        for idx, combination in enumerate(itertools.product(*slot_lists)):
            new_cost = sum(c.price for c in combination if c.origin == "marketplace")
            within_budget = req.budget_max is None or new_cost <= req.budget_max

            items: list[OutfitItemSpec] = [item.model_copy(update={"locked": True}) for item in req.locked_items]
            seen_ids = {it.product_id for it in items if it.product_id}
            duplicate_piece = False
            for cand in combination:
                pid = cand.product.id if cand.product else None
                if pid and pid in seen_ids:
                    duplicate_piece = True
                    break
                if pid:
                    seen_ids.add(pid)
                cand_gender = (
                    str(cand.product.attributes.get("gender") or "") if cand.product else None
                ) or infer_gender(cand.title)
                items.append(
                    OutfitItemSpec(
                        slot=cand.slot,
                        title=cand.title,
                        category=cand.slot,
                        color=cand.color,
                        style=cand.style,
                        gender=cand_gender,
                        price=0 if cand.origin == "wardrobe" else cand.price,
                        product_id=pid,
                        wardrobe_id=cand.wardrobe_id,
                        image_url=cand.image_url,
                        buy_url=cand.buy_url,
                        locked=False,
                    )
                )
            if duplicate_piece or not _outfit_gender_coherent(items):
                continue

            harmony, color_note = compute_color_harmony(
                [it.color for it in items],
                styles=[it.style for it in items],
                occasion=req.occasion,
            )
            wardrobe_bonus = 0.04 * sum(1 for c in combination if c.origin == "wardrobe")
            budget_bonus = 0.05 if (req.budget_max and new_cost <= req.budget_max * 0.85) else 0.0
            total_score = round(min(1.0, harmony + wardrobe_bonus + budget_bonus), 3)

            price_str = f"{new_cost:,}đ".replace(",", ".")
            budget_note = "" if within_budget else " (vượt nhẹ ngân sách — gần nhất trong kho)"
            reason = f"{color_note}; phù hợp dịp {req.occasion}; tổng mua thêm {price_str}{budget_note}."

            combo = OutfitCombo(
                combo_id=f"combo_{idx + 1}",
                items=items,
                total_new_price=new_cost,
                harmony_score=total_score,
                reason=reason,
                occasion_fit=req.occasion,
            )
            if within_budget:
                in_budget_combos.append((total_score, combo))
            else:
                over_budget_combos.append((total_score, combo))

        if in_budget_combos:
            scored_combos = sorted(in_budget_combos, key=lambda x: (-x[0], x[1].total_new_price))
        else:
            # Only fall back to closest over-budget combos when 0 combinations fit the strict cap
            scored_combos = sorted(over_budget_combos, key=lambda x: (x[1].total_new_price, -x[0]))

        # Ensure diversity across returned combos (avoid repeating the exact same items)
        selected: list[OutfitCombo] = []
        seen_signatures: set[tuple[str, ...]] = set()
        for _, combo in scored_combos:
            sig = tuple(sorted(it.title for it in combo.items))
            if sig in seen_signatures:
                continue
            seen_signatures.add(sig)
            selected.append(combo)
            if len(selected) >= req.num_combos:
                break

        return ComposeOutfitsResponse(combos=selected)
