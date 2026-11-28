from __future__ import annotations

import itertools
import uuid

from app.connectors.normalizers import normalize_color, normalize_style
from app.outfit.rules import score_combo as role_c_score_combo
from app.outfit.schemas import Occasion
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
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

        # 2. Reuse search + ranking pipeline for marketplace candidates
        color = req.target_attributes.get("color")
        style = req.target_attributes.get("style")
        kw = req.target_attributes.get("keyword") or req.slot
        intent = ParsedIntent(
            raw_query=f"{kw} {color or ''} {style or ''}".strip(),
            category=req.slot,
            keywords_vi=[str(kw)],
            gender=req.gender,
            color=color,
            style=style,
            occasion=req.occasion,
            price_max=req.budget_max,
        )
        search_res = await self._search.search(intent, limit_per_source=30)
        ranked = self._ranking.rank(search_res.products, intent, relevance_threshold=0.25)

        remaining_slots = max(0, req.limit - len(candidates))
        for card in ranked[:remaining_slots]:
            candidates.append(
                OutfitCandidate(
                    origin="marketplace",
                    slot=req.slot,
                    title=card.title,
                    color=card.attributes.get("color"),
                    style=card.attributes.get("style"),
                    price=card.price,
                    image_url=card.images[0] if card.images else None,
                    buy_url=card.affiliate_url or card.url,
                    source=card.source.value,
                    product=card,
                )
            )

        return FindAlternativesResponse(slot=req.slot, candidates=candidates)

    def compose_outfits(self, req: ComposeOutfitsRequest) -> ComposeOutfitsResponse:
        slot_names = list(req.candidate_slots.keys())
        slot_lists = [req.candidate_slots[s][:4] for s in slot_names if req.candidate_slots[s]]
        if not slot_lists:
            return ComposeOutfitsResponse(combos=[])

        scored_combos: list[tuple[float, OutfitCombo]] = []
        for idx, combination in enumerate(itertools.product(*slot_lists)):
            new_cost = sum(c.price for c in combination if c.origin == "marketplace")
            if req.budget_max is not None and new_cost > req.budget_max:
                continue

            items: list[OutfitItemSpec] = [item.model_copy(update={"locked": True}) for item in req.locked_items]
            for cand in combination:
                items.append(
                    OutfitItemSpec(
                        slot=cand.slot,
                        title=cand.title,
                        category=cand.slot,
                        color=cand.color,
                        style=cand.style,
                        price=0 if cand.origin == "wardrobe" else cand.price,
                        product_id=cand.product.id if cand.product else None,
                        wardrobe_id=cand.wardrobe_id,
                        image_url=cand.image_url,
                        buy_url=cand.buy_url,
                        locked=False,
                    )
                )

            harmony, color_note = compute_color_harmony(
                [it.color for it in items],
                styles=[it.style for it in items],
                occasion=req.occasion,
            )
            wardrobe_bonus = 0.04 * sum(1 for c in combination if c.origin == "wardrobe")
            budget_bonus = 0.05 if (req.budget_max and new_cost <= req.budget_max * 0.85) else 0.0
            total_score = round(min(1.0, harmony + wardrobe_bonus + budget_bonus), 3)

            price_str = f"{new_cost:,}đ".replace(",", ".")
            reason = f"{color_note}; phù hợp dịp {req.occasion}; tổng mua thêm {price_str}."

            combo = OutfitCombo(
                combo_id=f"combo_{idx + 1}",
                items=items,
                total_new_price=new_cost,
                harmony_score=total_score,
                reason=reason,
                occasion_fit=req.occasion,
            )
            scored_combos.append((total_score, combo))

        scored_combos.sort(key=lambda x: (-x[0], x[1].total_new_price))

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
