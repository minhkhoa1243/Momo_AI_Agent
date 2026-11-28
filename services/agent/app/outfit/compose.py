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
import random
from itertools import islice, product

from .rules import score_combo
from .schemas import (
    CandidateProduct,
    CandidateQuery,
    Combo,
    ComboItem,
    ComposeRequest,
    ComposeResponse,
    GarmentItem,
    Style,
)
from .trace import Tracer

CANDIDATES_PER_SLOT = 12  # số ứng viên lấy từ search cho mỗi slot
KEEP_TOP = 2  # luôn giữ 2 ứng viên tốt nhất của search …
SAMPLE_PER_SLOT = 6  # … cộng mẫu ngẫu nhiên (theo seed) cho đủ 6
MAX_ENUM = 3000  # trần số combo được chấm điểm
JITTER = 0.03  # nhiễu xếp hạng theo seed (shuffle)
DIVERSITY_PENALTY = 0.25  # phạt combo trùng món với combo đã chọn
COMBO_TTL_S = 2 * 3600

OCCASION_STYLE: dict[str, Style] = {
    "sport": "sporty",
    "casual": "casual",
    "date": "smart_casual",
    "work": "smart_casual",
    "party": "formal",
}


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


def sample_candidates(cands: list[CandidateProduct], rng: random.Random) -> list[CandidateProduct]:
    head, tail = cands[:KEEP_TOP], cands[KEEP_TOP:]
    return head + rng.sample(tail, min(len(tail), SAMPLE_PER_SLOT - len(head)))


class ComposeService:
    def __init__(self, search, flatlay, store, settings):
        self.search = search
        self.flatlay = flatlay
        self.store = store
        self.settings = settings

    async def _find(self, it: GarmentItem, req: ComposeRequest, gender, relax: bool) -> list[CandidateProduct]:
        occ = req.constraints.occasion
        q = CandidateQuery(
            category=it.category,
            gender=gender,
            style=None if relax else (OCCASION_STYLE[occ] if occ else it.style),
            price_max=None if relax else req.constraints.budget,
            limit=CANDIDATES_PER_SLOT,
        )
        return await self.search.search(q)

    async def run(self, req: ComposeRequest, request_id: str | None = None) -> ComposeResponse:
        tr = Tracer("compose", request_id)
        rng = random.Random(req.seed if req.seed is not None else 0)
        relaxed: list[str] = []
        gender = req.gender or next((i.gender for i in req.items if i.gender), None)

        with tr.sync_step("plan_slots") as s:
            locked = [i for i in req.items if i.locked]
            unlocked = [i for i in req.items if not i.locked]
            s["locked"] = ",".join(i.category for i in locked)
            s["unlocked"] = ",".join(i.category for i in unlocked)

        async with tr.step("search_candidates", provider=self.search.name) as s:
            results = await asyncio.gather(
                *(self._find(i, req, gender, False) for i in unlocked), return_exceptions=True
            )
            pools: dict[str, list[CandidateProduct]] = {}
            for it, res in zip(unlocked, results, strict=True):
                if isinstance(res, BaseException):
                    tr.fail("search_slot", f"{type(res).__name__}: {res}", slot=it.category)
                    res = []
                pools[it.id] = res
            s["sizes"] = ",".join(f"{i.category}={len(pools[i.id])}" for i in unlocked)

        # Slot rỗng → bỏ ràng buộc giá/style; vẫn rỗng → giữ nguyên món gốc (coi như khóa)
        for it in list(unlocked):
            if pools[it.id]:
                continue
            async with tr.step("relax", slot=it.category) as s:
                try:
                    pools[it.id] = await self._find(it, req, gender, True)
                except Exception as e:
                    tr.fail("relax_search", str(e), slot=it.category)
                if pools[it.id]:
                    relaxed.append(f"Bỏ giới hạn giá/phong cách cho {it.category}")
                else:
                    relaxed.append(f"Không tìm được {it.category} thay thế, giữ món gốc")
                    unlocked.remove(it)
                    locked.append(it.model_copy(update={"locked": True}))
                s["n"] = len(pools[it.id])

        # Món khóa có thể là ảnh cắt từ ảnh mẫu (không giá) hoặc sản phẩm thật từ thẻ "Phối đồ với món này"
        locked_items = [ComboItem(slot=i.category, locked=True, source_item=i, product=i.product) for i in locked]
        locked_price = sum(i.product.price for i in locked_items if i.product)

        with tr.sync_step("enumerate") as s:
            sampled = [sample_candidates(pools[i.id], rng) for i in unlocked]
            space = list(islice(product(*sampled), MAX_ENUM)) if unlocked else [()]
            s["n"] = len(space)

        with tr.sync_step("score") as s:
            scored: list[tuple[float, Combo]] = []
            for choice in space:
                new_items = [
                    ComboItem(slot=it.category, locked=False, product=p) for it, p in zip(unlocked, choice, strict=True)
                ]
                items = locked_items + new_items
                br, reason = score_combo([i.color for i in items], [i.style for i in items], req.constraints.occasion)
                new_cost = sum(i.product.price for i in new_items if i.product)
                budget = req.constraints.budget  # ngân sách chỉ áp cho phần CÒN LẠI (Overview §4.1)
                combo = Combo(
                    id=combo_id(items),
                    items=items,
                    total_price=new_cost + locked_price,
                    within_budget=budget is None or new_cost <= budget,
                    score=br,
                    reason=reason,
                )
                scored.append((br.total + rng.uniform(0, JITTER), combo))
            s["n"] = len(scored)

        with tr.sync_step("budget_filter") as s:
            ok = [x for x in scored if x[1].within_budget]
            if not ok and scored:
                relaxed.append("Không có combo nào trong ngân sách — hiển thị combo gần nhất")
                ok = sorted(scored, key=lambda x: x[1].total_price)[: max(20, req.num_combos)]
            s["in_budget"] = len(ok)

        with tr.sync_step("select_diverse") as s:
            chosen = self._select(ok, req.num_combos)
            s["n"] = len(chosen)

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
