"""Pipeline 2 — Phối đồ / Shuffle (C6, + tool compose_outfits của B11). Endpoint: POST /v1/outfit/compose

    plan_slots → search_candidates (song song, mỗi slot chưa khóa) → relax (nếu slot rỗng)
    → enumerate (tích Đề-các, có giới hạn) → score (rules.py) → budget_filter
    → select_diverse (3–4 combo khác nhau) → flatlay (song song) → save_combos

"Shuffle lại" = gọi lại với seed khác: seed đổi cách lấy mẫu ứng viên + nhiễu nhỏ khi xếp hạng,
nên ra combo khác nhưng vẫn là combo tốt.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import re
import time
from itertools import islice, product

from app.connectors.context_enrichment import check_context_compatibility
from app.connectors.normalizers import classify_fashion_title, infer_color, infer_gender, normalize_color
from app.providers.database import normalize_vi
from app.schemas.product import product_slot

from .rules import score_combo
from .schemas import (
    CandidateProduct,
    CandidateQuery,
    Category,
    Combo,
    ComboItem,
    ComposeRequest,
    ComposeResponse,
    GarmentItem,
    Gender,
    Style,
)
from .style_blueprints import plan_dynamic_blueprint
from .style_inspiration import StyleRecommendation, StyleSlot
from .styling_scope import CORE_SLOTS, resolve_scope
from .trace import Tracer

log = logging.getLogger(__name__)

CANDIDATES_PER_SLOT = 12  # số ứng viên lấy từ search cho mỗi slot
KEEP_TOP = 2  # luôn giữ 2 ứng viên tốt nhất của search …
SAMPLE_PER_SLOT = 6  # … cộng mẫu ngẫu nhiên (theo seed) cho đủ 6
MAX_ENUM = 3000  # trần số combo được chấm điểm
JITTER = 0.012  # nhiễu xếp hạng theo seed (shuffle)
DIVERSITY_PENALTY = 0.25  # phạt combo trùng món với combo đã chọn
COMBO_TTL_S = 2 * 3600
# Styling Assistant: stop opening new fallback tiers after this (BFF compose deadline is 45 s).
STYLING_DEADLINE_S = 26.0
# Soft style-cue boost per slot (style_score is 0–1.25). Outweighs a missing colour word in a title.
STYLE_WEIGHT = 0.3

OCCASION_STYLE: dict[str, Style] = {
    "sport": "sporty",
    "casual": "casual",
    "date": "smart_casual",
    "work": "smart_casual",
    "party": "formal",
}

_SLEEVE_LENGTHS = {
    "long": ("dai tay", "tay dai", "long sleeve", "long sleeves"),
    "short": ("coc tay", "tay coc", "ngan tay", "tay ngan", "short sleeve", "short sleeves"),
    "sleeveless": ("sat nach", "khong tay", "ba lo", "sleeveless"),
}
_VISUAL_DETAILS = (
    ("ong rong", "wide leg", "wide legs", "palazzo"),
    ("ong suong", "straight leg", "straight fit"),
    ("linen", "vai lanh", "vai dui"),
    ("nhung gan", "corduroy"),
    ("da lon", "suede"),
    ("mui vuong", "square toe"),
)
_LIGHT_NEUTRALS = {"white", "cream", "beige"}
_DARK_NEUTRALS = {"black", "navy"}
_CHILDRENSWEAR = re.compile(
    r"\b(?:tre em|tre nho|be gai|be trai|cho be|quan ao be|so sinh|thieu nhi|hoc sinh tieu hoc|"
    r"baby|babies|toddler[s]?|kid[s]?|child(?:ren)?|infant[s]?|junior[s]?|youth|grade school|"
    r"little (?:boys?|girls?)|boys|girls)\b"
)
# Accessories that must NEVER be placed into upper head/neck anatomical slots on the Studio stage
_NON_HEAD_ACCESSORY_RE = re.compile(
    r"\b(?:that lung|day nit|belts?|vi da|vi nam|vi nu|vi cam tay|wallets?|card\s*holders?|"
    r"tat chan|vo chan|tat co|socks?|ca vat|necktie|bow\s*tie|do lot|quan lot|boxer|briefs?|"
    r"dong ho|watches?|nuoc hoa|perfume|moc khoa|keychain|khan tay|handkerchief|găng tay|gang tay|gloves?)\b"
)
_HEAD_ACCESSORY_RE = re.compile(
    r"\b(?:mu|non|caps?|beanies?|bucket|hats?|berets?|visors?|kinh|sunglass\w*|eyewear|gong kinh|"
    r"day chuyen|vong co|necklaces?|pendants?|chokers?)\b"
)
_PACKAGED_OR_FOLDED_RE = re.compile(r"\b(?:hop qua|qua tang|tang kem hop|gap san|dong hop|gift\s*box|gift\s*set)\b")
_STIFF_OFFICE_RE = re.compile(r"\b(?:trung nien|cong so|van phong|doanh nhan)\b")
_ATHLETIC_SHOE_RE = re.compile(r"\b(?:chay bo|running|tap gym|training|bong ro|da bong|football|soccer)\b")
_FORMAL_SHOE_RE = re.compile(r"\b(?:giay tay|oxford|derby|loafer|giay luoi|giay da nam)\b")
_FORMAL_BOTTOM_RE = re.compile(r"\b(?:quan tay|quan au|tailored|trousers?)\b")
_ATHLETIC_BOTTOM_RE = re.compile(r"\b(?:quan dui|the thao|jogger|gym|running|short the thao)\b")
_GARMENT_TYPES = {
    "shoes": (
        ("giay chay bo", "running", "giay tap gym", "training"),
        ("giay bong ro", "basketball", "giay da bong", "football", "soccer"),
        ("loafer", "loafers", "giay luoi", "giay moi"),
        ("oxford", "derby", "giay tay"),
        ("sneaker", "sneakers", "trainer", "trainers", "giay the thao"),
        ("cao got", "heels", "heel", "pump", "pumps"),
        ("bup be", "ballet flat", "ballet flats", "flat shoes"),
        ("sandal", "sandals"),
        ("dep suc", "giay suc", "mule", "mules", "clog", "clogs"),
        ("boot", "boots", "bot"),
    ),
    "tops": (
        ("ao polo", "polo"),
        ("ao thun", "ao phong", "t shirt", "tee"),
        ("ao blouse", "blouse"),
        ("ao so mi", "so mi", "button down", "shirt"),
    ),
    "bottoms": (
        ("quan short", "quan dui", "quan ngan", "shorts"),
        ("quan jean", "quan jeans", "jean", "jeans", "quan bo"),
        ("quan tay", "quan au", "trousers"),
        ("chan vay", "skirt"),
        ("jogger", "joggers"),
    ),
}


def _padded_title(value: str) -> str:
    return f" {' '.join(re.findall(r'[a-z0-9]+', normalize_vi(value)))} "


def _effective_product_gender(product: CandidateProduct | None, source_item: GarmentItem | None = None) -> str:
    """Resolve concrete garment gender (male / female / unisex) checking both metadata and title."""
    if product is not None:
        title_g = infer_gender(product.title, default="unisex")
        meta_g = (product.gender or str(product.attributes.get("gender") or "unisex")).lower()
        if title_g in {"male", "female"}:
            return title_g
        if meta_g in {"male", "female"}:
            return meta_g
    if source_item is not None and source_item.gender in {"male", "female"}:
        return source_item.gender
    return "unisex"


def _combo_gender_coherent(items: list[ComboItem], requested_gender: Gender | None) -> bool:
    """Ensure an outfit NEVER mixes men's and women's garments in the same combo."""
    genders = {
        g for item in items if (g := _effective_product_gender(item.product, item.source_item)) in {"male", "female"}
    }
    if len(genders) > 1:
        return False
    if requested_gender in {"male", "female"} and genders and requested_gender not in genders:
        return False
    return True


def _matches_style(product: CandidateProduct, gender: Gender | None, guidance: StyleSlot | None) -> bool:
    title = _padded_title(product.title)
    age = _padded_title(str(product.attributes.get("age_group") or ""))
    if _CHILDRENSWEAR.search(title + age) or (product.category == "shoes" and " gs " in title):
        return False
    if _PACKAGED_OR_FOLDED_RE.search(title):
        return False
    if product.category == "accessories":
        if _NON_HEAD_ACCESSORY_RE.search(title) or not _HEAD_ACCESSORY_RE.search(title):
            return False
    if gender in {"male", "female"}:
        title_gender = infer_gender(product.title)
        if title_gender not in {gender, "unisex"} or product.gender not in {None, gender, "unisex"}:
            return False
    if guidance:
        keyword = _padded_title(guidance.keyword)
        types = _GARMENT_TYPES.get(product.category, ())
        target = next((terms for terms in types if any(f" {term} " in keyword for term in terms)), ())
        if target:
            actual = next((terms for terms in types if any(f" {term} " in title for term in terms)), ())
            return target == actual
    return True


def _combo_quality_adjustment(items: list[ComboItem], occasion: str | None) -> float:
    """
    General data-driven quality & style-coherence adjustment:
    - Rewards verified v4 studio cutouts and proven rating/sales signals.
    - Penalizes stiff formal/middle-aged office garments on relaxed/date/street/sport occasions.
    - Penalizes clear footwear-vs-bottoms formality clashes (e.g. running shoes + dress trousers).
    """
    from .product_cutout import is_current_cutout_url

    adj = 0.0
    bottom_titles: list[str] = []
    shoe_titles: list[str] = []
    relaxed_occ = occasion in {"casual", "date", "sport"}

    for item in items:
        p = item.product
        if p is None:
            continue
        t = _padded_title(p.title)
        if item.slot == "bottoms":
            bottom_titles.append(t)
        elif item.slot == "shoes":
            shoe_titles.append(t)
        if is_current_cutout_url(p.attributes.get("cutout_url")):
            adj += 0.10
        if (p.rating or 0.0) >= 4.5 or (p.sold_count or 0) >= 10:
            adj += 0.03
        if relaxed_occ and _STIFF_OFFICE_RE.search(t):
            adj -= 0.24

    for bt in bottom_titles:
        for st in shoe_titles:
            if _FORMAL_BOTTOM_RE.search(bt) and _ATHLETIC_SHOE_RE.search(st):
                adj -= 0.18
            elif _ATHLETIC_BOTTOM_RE.search(bt) and _FORMAL_SHOE_RE.search(st):
                adj -= 0.18
    return adj


def _sleeve_length(value: str) -> str | None:
    for length, terms in _SLEEVE_LENGTHS.items():
        if any(f" {term} " in value for term in terms):
            return length
    return None


def _visual_match(product: CandidateProduct, slot: StyleSlot) -> float:
    title = _padded_title(product.title)
    reference = _padded_title(slot.keyword)
    reference_sleeve = _sleeve_length(reference)
    product_sleeve = _sleeve_length(title)
    if reference_sleeve and product_sleeve and product_sleeve != reference_sleeve:
        return -1
    reference_color = normalize_color(slot.color)
    product_color = normalize_color(product.attributes.get("color")) or infer_color(product.title)
    if (reference_color in _LIGHT_NEUTRALS and product_color in _DARK_NEUTRALS) or (
        reference_color in _DARK_NEUTRALS and product_color in _LIGHT_NEUTRALS
    ):
        return -1
    dimensions = (*_VISUAL_DETAILS, *_SLEEVE_LENGTHS.values())
    matches = sum(
        any(f" {term} " in reference for term in terms) and any(f" {term} " in title for term in terms)
        for terms in dimensions
    )
    return matches + 0.75 * bool(reference_color and reference_color == product_color)


def combo_id(items: list[ComboItem]) -> str:
    key = "|".join(
        sorted(
            f"{i.slot}:{i.product.id}"
            if i.product
            else f"{i.slot}:locked:{i.source_item.image_url if i.source_item else ''}"
            for i in items
        )
    )
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _merge_items(base: list[ComboItem], extra: list[ComboItem]) -> list[ComboItem]:
    unique = {item.product.id: item for item in [*base, *extra] if item.product}
    return list(unique.values())[:15]


def sample_candidates(cands: list[CandidateProduct], rng: random.Random) -> list[CandidateProduct]:
    head, tail = cands[:KEEP_TOP], cands[KEEP_TOP:]
    return head + rng.sample(tail, min(len(tail), SAMPLE_PER_SLOT - len(head)))


class ComposeService:
    def __init__(self, search, flatlay, store, settings, inspiration=None):
        self.search = search
        self.flatlay = flatlay
        self.store = store
        self.settings = settings
        self.inspiration = inspiration

    @staticmethod
    def _infer_context_from_request(req: ComposeRequest) -> tuple[str | None, str | None]:
        """Infer effective (occasion, climate) from explicit constraints + free-text style_query."""
        occ: str | None = req.constraints.occasion
        clim: str | None = req.constraints.climate
        if req.style_query:
            norm = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(req.style_query)).strip()} "
            if not occ:
                if any(k in norm for k in (" cong so ", " di lam ", " office ", " work ", " phong van ")):
                    occ = "work"
                elif any(k in norm for k in (" du tiec ", " di tiec ", " dam cuoi ", " party ", " wedding ")):
                    occ = "party"
                elif any(k in norm for k in (" hen ho ", " date ")):
                    occ = "date"
                elif any(k in norm for k in (" the thao ", " gym ", " chay bo ", " sport ")):
                    occ = "sport"
                elif any(k in norm for k in (" di bien ", " beach ")):
                    occ = "beach"
            if not clim:
                if any(k in norm for k in (" di bien ", " mua he ", " troi nong ", " sai gon ", " summer ", " hot ")):
                    clim = "hot"
                elif any(
                    k in norm for k in (" da lat ", " mua dong ", " thu dong ", " troi lanh ", " winter ", " cold ")
                ):
                    clim = "cold"
        return occ, clim

    async def _find(
        self,
        it: GarmentItem,
        req: ComposeRequest,
        gender,
        relax: bool,
        guidance: StyleSlot | None = None,
        *,
        unlocked_count: int = 1,
    ) -> list[CandidateProduct]:
        eff_occ, eff_clim = self._infer_context_from_request(req)
        occ = req.constraints.occasion
        category = it.category

        slot_price_max = None if relax else req.constraints.budget
        if slot_price_max is not None and req.fast_mode and unlocked_count >= 2:
            # Avoid filling slot pools with single items consuming >80% of the entire multi-slot outfit budget
            slot_price_max = max(50_000, int(slot_price_max * 0.78))

        q = CandidateQuery(
            category=category,
            gender=gender,
            keyword=guidance.keyword if guidance else None,
            style=guidance.style
            if guidance and guidance.style
            else (None if relax else (OCCASION_STYLE[occ] if occ else it.style)),
            occasion=eff_occ,
            climate=None if relax else eff_clim,
            forbid_multipack=True,
            require_studio_ready=True,
            fast_mode=req.fast_mode,
            price_max=slot_price_max,
            limit=18 if req.fast_mode else CANDIDATES_PER_SLOT,
        )
        products = await self.search.search(q)

        def _accept(p: CandidateProduct, strict_guidance: StyleSlot | None) -> bool:
            expected_slot = product_slot(category, it.product.title if it.product else "")
            if p.category != category or p.slot != expected_slot:
                return False
            if p.attributes.get("studio_ready") is False:
                return False
            return self._fits_context(p, gender, eff_occ, eff_clim, strict_guidance)

        filtered = [p for p in products if _accept(p, guidance)]
        if not filtered and req.fast_mode and guidance is not None:
            # In fast_mode (uncited archetype/Gemini shuffle), allow other context-valid subtypes (e.g. dress shirt vs polo)
            filtered = [p for p in products if _accept(p, None)]
        return filtered

    @staticmethod
    def _fits_context(
        candidate: CandidateProduct,
        gender: Gender | None,
        occasion: str | None,
        climate: str | None,
        guidance: StyleSlot | None = None,
    ) -> bool:
        if candidate.category == "shoes" and classify_fashion_title(candidate.title) != "shoes":
            return False
        if not _matches_style(candidate, gender, guidance):
            return False
        allowed, _ = check_context_compatibility(candidate, occasion=occasion, climate=climate, forbid_multipack=True)
        return allowed

    async def run(self, req: ComposeRequest, request_id: str | None = None) -> ComposeResponse:
        if req.styling_assistant:
            return await self._run_styling(req, request_id)
        tr = Tracer("compose", request_id)
        rng = random.Random(req.seed if req.seed is not None else 0)
        relaxed: list[str] = []
        unavailable_slots: list[str] = []
        reused_existing = False
        gender = req.gender or next((i.gender for i in req.items if i.gender in {"male", "female"}), None)
        if gender is None:
            # Propagate explicit gender from any locked product so suggested slots match it!
            for item in req.items:
                if item.locked and item.product is not None:
                    lg = _effective_product_gender(item.product, item)
                    if lg in {"male", "female"}:
                        gender = lg  # type: ignore[assignment]
                        break
        profile = req.user_preferences
        if profile:
            gender = gender or (profile.gender if profile.gender in {"male", "female", "unisex"} else None)
            constraints = req.constraints
            if constraints.budget is None and profile.default_budget is not None:
                constraints = constraints.model_copy(update={"budget": profile.default_budget})
            req = req.model_copy(update={"constraints": constraints, "gender": gender})
        occasion, climate = self._infer_context_from_request(req)
        liked = {normalize_color(value) for value in profile.liked_colors} - {None} if profile else set()
        avoided = {normalize_color(value) for value in profile.avoided_colors} - {None} if profile else set()
        wants_reference = bool(req.style_query and req.style_query.strip())
        recommendation = StyleRecommendation()
        if wants_reference and self.inspiration:
            async with tr.step("find_style_references") as step:
                recommendation = await self.inspiration.recommend(req)
                step["references"] = len(recommendation.references)
                if recommendation.photo:
                    step["photo_provider"] = recommendation.photo.provider
        plan = recommendation.plan
        if wants_reference and not plan:
            return ComposeResponse(combos=[], reference_status="unavailable", latency_ms=tr.elapsed_ms)
        guidance = {slot.category: slot for slot in plan.slots} if plan else {}

        with tr.sync_step("plan_slots") as s:
            locked = [i for i in req.items if i.locked]
            unlocked = [i for i in req.items if not i.locked]
            s["locked"] = ",".join(i.category for i in locked)
            s["unlocked"] = ",".join(i.category for i in unlocked)

        visual_fit: dict[tuple[str, str], float] = {}
        async with tr.step("search_candidates", provider=self.search.name) as s:
            searchable = [item for item in unlocked if not plan or item.category in guidance]
            results = await asyncio.gather(
                *(
                    self._find(
                        i,
                        req,
                        gender,
                        False,
                        guidance.get(i.category),
                        unlocked_count=len(unlocked),
                    )
                    for i in searchable
                ),
                return_exceptions=True,
            )
            pools: dict[str, list[CandidateProduct]] = {item.id: [] for item in unlocked}
            for it, res in zip(searchable, results, strict=True):
                if isinstance(res, BaseException):
                    tr.fail("search_slot", f"{type(res).__name__}: {res}", slot=it.category)
                    res = []
                if recommendation.photo and (slot := guidance.get(it.category)):
                    close = [(fit, candidate) for candidate in res if (fit := _visual_match(candidate, slot)) >= 0]
                    res = [candidate for _, candidate in sorted(close, key=lambda pair: -pair[0])]
                    visual_fit.update({(it.category, candidate.id): fit for fit, candidate in close})
                pools[it.id] = res
            s["sizes"] = ",".join(f"{i.category}={len(pools[i.id])}" for i in unlocked)

        # Slot rỗng → bỏ ràng buộc giá/style (song song); vẫn rỗng → giữ nguyên món gốc (coi như khóa)
        empty_no_plan: list[GarmentItem] = []
        for it in list(unlocked):
            if pools[it.id]:
                continue
            if plan:
                slot = guidance.get(it.category)
                existing = it.product
                if (
                    existing
                    and existing.source != "demo"
                    and self._fits_context(existing, gender, occasion, climate, slot)
                    and (not recommendation.photo or not slot or _visual_match(existing, slot) >= 0)
                ):
                    unlocked.remove(it)
                    locked.append(it.model_copy(update={"locked": True}))
                    reused_existing = True
                    relaxed.append(f"Giữ món {it.category} hiện tại vì chưa tìm được món thay phù hợp")
                else:
                    unlocked.remove(it)
                    unavailable_slots.append(it.id)
                    relaxed.append(f"Chưa tìm được món {it.category} phù hợp")
                continue
            empty_no_plan.append(it)

        if empty_no_plan:
            async with tr.step("relax", slot=",".join(i.category for i in empty_no_plan)) as s:
                relax_results = await asyncio.gather(
                    *(self._find(it, req, gender, True) for it in empty_no_plan),
                    return_exceptions=True,
                )
                found_total = 0
                for it, r_res in zip(empty_no_plan, relax_results, strict=True):
                    if isinstance(r_res, BaseException):
                        tr.fail("relax_search", str(r_res), slot=it.category)
                        r_res = []
                    pools[it.id] = r_res
                    found_total += len(r_res)
                    if r_res:
                        relaxed.append(f"Bỏ giới hạn giá/phong cách cho {it.category}")
                    elif (
                        it.product
                        and it.product.source != "demo"
                        and self._fits_context(it.product, gender, occasion, climate)
                    ):
                        reused_existing = True
                        relaxed.append(f"Không tìm được {it.category} thay thế, giữ món gốc")
                        unlocked.remove(it)
                        locked.append(it.model_copy(update={"locked": True}))
                    else:
                        unlocked.remove(it)
                        unavailable_slots.append(it.id)
                s["n"] = found_total

        # Món khóa có thể là ảnh cắt từ ảnh mẫu (không giá) hoặc sản phẩm thật từ thẻ "Phối đồ với món này"
        locked_items = []
        for item in locked:
            if item.product and not _matches_style(item.product, gender, None):
                unavailable_slots.append(item.id)
                relaxed.append(f"Không dùng món {item.category} vì không phù hợp đối tượng")
                continue
            if item.category == "shoes" and item.product and classify_fashion_title(item.product.title) != "shoes":
                item = item.model_copy(update={"product": None, "image_url": None})
            locked_items.append(ComboItem(slot=item.category, locked=True, source_item=item, product=item.product))

        with tr.sync_step("enumerate") as s:
            sampled = [
                pools[i.id][:SAMPLE_PER_SLOT]
                if (plan and recommendation.photo)
                else sample_candidates(pools[i.id], rng)
                for i in unlocked
            ]
            space = list(islice(product(*sampled), MAX_ENUM)) if unlocked else [()]
            s["n"] = len(space)

        eff_occ_score, _ = self._infer_context_from_request(req)
        with tr.sync_step("score") as s:
            scored: list[tuple[float, Combo]] = []
            for choice in space:
                new_items = [
                    ComboItem(slot=it.category, locked=False, product=p) for it, p in zip(unlocked, choice, strict=True)
                ]
                items = locked_items + new_items
                if not items or not _combo_gender_coherent(items, gender):
                    continue
                colors = [normalize_color(item.color) for item in items]
                br, reason = score_combo(
                    colors,
                    [i.style for i in items],
                    req.constraints.occasion,
                    locale=req.locale,
                )
                quality_adj = _combo_quality_adjustment(items, eff_occ_score)
                color_preference = 0.045 * sum(color in liked for color in colors) - 0.08 * sum(
                    color in avoided for color in colors
                )
                fit_preference = 0.0
                if profile:
                    for item in new_items:
                        size = (
                            profile.bottom_size
                            if item.slot == "bottoms"
                            else profile.top_size
                            if item.slot in {"tops", "outerwear", "dresses"}
                            else None
                        )
                        sizes = item.product.attributes.get("sizes") if item.product else None
                        if (
                            size
                            and isinstance(sizes, list)
                            and any(str(value).casefold() == size.casefold() for value in sizes)
                        ):
                            fit_preference += 0.025
                style_preference = 0.025 * sum(item.style in profile.styles for item in new_items) if profile else 0.0
                preference = color_preference + fit_preference + style_preference
                budget = req.constraints.budget  # ngân sách chỉ áp cho phần CÒN LẠI (Overview §4.1)
                combo = Combo(
                    id=combo_id(items),
                    items=items,
                    score=br,
                    reason=reason,
                )
                combo.within_budget = budget is None or combo.total_price <= budget
                if plan:
                    match = sum(
                        (
                            visual_fit.get((item.slot, item.product.id), 0)
                            if recommendation.photo and item.product
                            else bool((color := normalize_color(slot.color)) and color == normalize_color(item.color))
                        )
                        + bool(slot.style and slot.style == item.style)
                        for item in new_items
                        if (slot := guidance.get(item.slot))
                    )
                    shuffle_noise = 0.0 if recommendation.photo else rng.uniform(0, JITTER)
                    scored.append(
                        (
                            br.total
                            + quality_adj
                            + preference
                            + (0.17 if recommendation.photo else 0.07) * match
                            + shuffle_noise,
                            combo,
                        )
                    )
                else:
                    scored.append((br.total + quality_adj + preference + rng.uniform(0, JITTER), combo))
            s["n"] = len(scored)

        with tr.sync_step("budget_filter") as s:
            ok = [x for x in scored if x[1].within_budget]
            if plan and not unlocked and not reused_existing:
                ok = []
            if not ok and scored and not plan and req.include_flatlay:
                relaxed.append("Không có combo nào trong ngân sách — hiển thị combo gần nhất")
                ok = sorted(scored, key=lambda x: x[1].total_price)[: max(20, req.num_combos)]
            s["in_budget"] = len(ok)

        with tr.sync_step("select_diverse") as s:
            chosen = self._select(ok, req.num_combos)
            s["n"] = len(chosen)

        if req.include_flatlay:
            async with tr.step("flatlay") as s:
                urls = await asyncio.gather(*(self.flatlay.build(c) for c in chosen), return_exceptions=True)
                for c, u in zip(chosen, urls, strict=True):
                    c.flatlay_url = None if isinstance(u, BaseException) else u
                s["ok"] = sum(1 for c in chosen if c.flatlay_url)

        async with tr.step("save_combos"):
            for c in chosen:
                await self.store.set(f"combo:{c.id}", c.model_dump_json(), COMBO_TTL_S)

        return ComposeResponse(
            combos=chosen,
            relaxed_constraints=relaxed,
            latency_ms=tr.elapsed_ms,
            trace=tr.steps if self.settings.debug_trace else None,
            references=recommendation.references,
            unavailable_slot_ids=unavailable_slots,
            reference_photo=recommendation.photo,
            reference_status="used" if plan else None,
            style_summary=plan.summary if plan else None,
        )

    async def _run_styling(self, req: ComposeRequest, request_id: str | None) -> ComposeResponse:
        scope = resolve_scope(req)
        tr = Tracer("compose", request_id)
        deadline = time.monotonic() + STYLING_DEADLINE_S
        if scope.dynamic_prompt:
            # Unseen free-text style: LLM planner → tiered Vietnamese garment queries (heuristic on failure).
            async with tr.step("plan_dynamic_style") as step:
                llm = getattr(self.inspiration, "llm", None)
                planned = await plan_dynamic_blueprint(llm, scope.dynamic_prompt, scope.gender, scope.bp)
                step["planner"] = "heuristic" if planned is scope.bp else "llm"
                step["blueprint"] = planned.key
                scope = scope.with_blueprint(planned)
        budget = scope.budget
        fixed = {
            item.category: ComboItem(slot=item.category, locked=True, source_item=item, product=item.product)
            for item in req.items
            if item.locked and item.product and scope.accepts(item.product, item.category)
        }
        open_slots = [category for category in CORE_SLOTS if category not in fixed]
        fixed_price = sum(item.product.price for item in fixed.values() if item.product)
        fetched: dict[tuple[str, str, int | None], list[CandidateProduct]] = {}
        tier_log: dict[str, list[str]] = {category: [] for category in open_slots}

        async def fetch(category: Category, keyword: str, cap: int | None) -> list[CandidateProduct]:
            key = (category, keyword, cap)
            if key in fetched:
                return fetched[key]
            # Layering tops (hoodie, bomber, sweater) are filed under outerwear by the title classifier.
            search_category: Category = (
                "outerwear" if category == "tops" and classify_fashion_title(keyword) == "outerwear" else category
            )
            query = CandidateQuery(
                category=search_category,
                keyword=keyword,
                gender=scope.gender,
                occasion=scope.occasion,
                styling_theme=scope.theme,
                styling_style=scope.bp.key,
                styling_slot=category,
                allow_utility=scope.utility,
                forbid_multipack=True,
                require_studio_ready=True,
                price_max=cap,
                limit=40,
            )
            try:
                candidates = await self.search.search(query)
            except Exception as exc:
                tr.fail("search_styling_slot", type(exc).__name__, slot=category)
                candidates = []
            valid = []
            for entry in candidates:
                if not scope.accepts(entry, category) or (cap is not None and entry.price > cap):
                    continue
                if entry.category != category:
                    entry = entry.model_copy(update={"category": category})
                valid.append(entry)
            fetched[key] = valid
            log.info(
                "styling slot=%s tier_query=%r cap=%s upstream=%d accepted=%d",
                category,
                keyword,
                cap,
                len(candidates),
                len(valid),
            )
            return valid

        async def slot_candidates(category: Category, cap: int | None, *, exhaustive: bool = False):
            """Tier 1 style-specific → Tier 2 synonyms (if < 3) → Tier 3 broad garment (if still 0)."""
            found: dict[str, CandidateProduct] = {}
            for index, queries in enumerate(scope.tiers(category)):
                if not queries:
                    continue
                if index and time.monotonic() > deadline:
                    tier_log[category].append(f"t{index + 1}=skipped_deadline")
                    break
                batches = await asyncio.gather(*(fetch(category, keyword, cap) for keyword in queries))
                before = len(found)
                for batch in batches:
                    for entry in batch:
                        found.setdefault(entry.id, entry)
                if not exhaustive:
                    tier_log[category].append(f"t{index + 1}={len(found) - before}")
                if not exhaustive and ((index == 0 and len(found) >= 3) or (index == 1 and found)):
                    break
            return list(found.values())

        def shortlist(category: Category, candidates: list[CandidateProduct]) -> list[ComboItem]:
            # Style cues rank first (soft); cheapest options stay available for the budget solver.
            ranked = sorted(candidates, key=lambda entry: -scope.style_score(entry, category))
            cheapest = sorted(candidates, key=lambda entry: entry.price)[:5]
            picked = {entry.id: entry for entry in [*ranked[:10], *cheapest]}
            return [ComboItem(slot=category, locked=False, product=entry) for entry in picked.values()]

        async def pools_for(cap: int | None, *, exhaustive: bool = False, only: list[int] | None = None):
            indexes = only if only is not None else list(range(len(open_slots)))
            results = await asyncio.gather(
                *(slot_candidates(open_slots[i], cap, exhaustive=exhaustive) for i in indexes)
            )
            return {i: shortlist(open_slots[i], found) for i, found in zip(indexes, results, strict=True)}

        def assemble(pools: list[list[ComboItem]]) -> list[tuple[float, Combo]]:
            scored = []
            for choice in product(*pools):
                items = [*fixed.values(), *choice]
                ids = [item.product.id for item in items if item.product]
                if len(ids) != len(set(ids)):
                    continue
                scores, reason = score_combo(
                    [normalize_color(item.color) for item in items],
                    [item.style for item in items],
                    scope.occasion,
                    locale=req.locale,
                )
                combo = Combo(id=combo_id(items), items=items, score=scores, reason=reason)
                combo.within_budget = budget is None or combo.outfit_total <= budget
                allocation = {"tops": 0.30, "bottoms": 0.30, "shoes": 0.40}
                balance = sum(
                    abs(item.product.price / combo.outfit_total - allocation[item.slot])
                    for item in items
                    if item.product and item.slot in allocation
                )
                rating = sum((item.product.rating or 0) / 5 for item in items if item.product)
                style = sum(scope.style_score(item.product, item.slot) for item in choice if item.product)
                scored.append((scores.total + 0.02 * rating - 0.05 * balance + STYLE_WEIGHT * style, combo))
            return scored

        async with tr.step("search_styling_candidates") as step:
            cap = max(0, budget - fixed_price - 1) if budget is not None else None
            found = await pools_for(cap)
            pools = [found[i] for i in range(len(open_slots))]
            scored = assemble(pools)
            available = [entry for entry in scored if entry[1].within_budget]
            if not available and open_slots and time.monotonic() <= deadline:
                # Try every tier (cached queries are not re-fetched) before reporting a shortage.
                more = await pools_for(cap, exhaustive=True)
                pools = [_merge_items(pools[i], more[i]) for i in range(len(open_slots))]
                scored = assemble(pools)
                available = [entry for entry in scored if entry[1].within_budget]
            if budget is not None and not available and not scored and time.monotonic() <= deadline:
                # A strict per-item cap can empty a slot. Only revisit those slots without a cap.
                missing = [index for index, items in enumerate(pools) if not items]
                expanded = await pools_for(None, only=missing)
                for index, items in expanded.items():
                    pools[index] = items
                scored = assemble(pools)
                available = [entry for entry in scored if entry[1].within_budget]
            step["sizes"] = ",".join(f"{slot}={len(items)}" for slot, items in zip(open_slots, pools, strict=True))
            step["tiers"] = ";".join(f"{slot}:{','.join(log_)}" for slot, log_ in tier_log.items())
            step["blueprint"] = scope.bp.key
        log.info(
            "styling request style=%s gender=%s budget=%s pools=%s tiers=%s combos_in_budget=%d",
            scope.bp.key,
            scope.gender,
            budget,
            step.get("sizes"),
            step.get("tiers"),
            len(available),
        )

        combos = self._select(available, req.num_combos)
        if not combos and scored:
            combos = [min(scored, key=lambda entry: (entry[1].outfit_total, -entry[0]))[1]]
        if req.include_flatlay and combos:
            images = await asyncio.gather(*(self.flatlay.build(combo) for combo in combos), return_exceptions=True)
            for combo, image in zip(combos, images, strict=True):
                if isinstance(image, str):
                    combo.flatlay_url = image
        for combo in combos:
            await self.store.set(f"combo:{combo.id}", combo.model_dump_json(), COMBO_TTL_S)
        return ComposeResponse(
            combos=combos,
            unavailable_slot_ids=[slot for slot, items in zip(open_slots, pools, strict=True) if not items],
            latency_ms=tr.elapsed_ms,
            trace=tr.steps if self.settings.debug_trace else None,
            assistant_style=scope.theme,
            assistant_style_label=scope.label,
            assistant_budget=budget,
            assistant_gender=scope.gender,
        )

    @staticmethod
    def _select(scored: list[tuple[float, Combo]], n: int) -> list[Combo]:
        """Chọn tham lam: mỗi lượt lấy combo có (điểm − phạt trùng món) cao nhất."""
        pool = sorted(scored, key=lambda x: -x[0])[:300]
        chosen: list[Combo] = []
        used: list[set[str]] = []
        seen_ids: set[str] = set()
        while pool and len(chosen) < n:

            def adj(x: tuple[float, Combo]) -> float:
                ids = {i.product.id for i in x[1].items if i.product}
                if not ids or not used:
                    return x[0]
                overlap = max(len(ids & u) / len(ids) for u in used)
                return x[0] - DIVERSITY_PENALTY * overlap

            best = max(pool, key=adj)
            pool.remove(best)
            if best[1].id in seen_ids:
                continue
            seen_ids.add(best[1].id)
            chosen.append(best[1])
            used.append({i.product.id for i in best[1].items if i.product})
        return chosen
