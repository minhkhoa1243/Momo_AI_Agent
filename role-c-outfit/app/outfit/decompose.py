"""Pipeline 1 — Tách món (C4). Endpoint: POST /v1/outfit/decompose

    load_image → vision (provider chính, lỗi thì fallback heuristic) → normalize → crop_items

Đầu ra: danh sách GarmentItem, mỗi món có ảnh cắt (image_url) để dùng cho flat-lay / render khi
người dùng KHÓA món đó.
"""

from __future__ import annotations

import asyncio
import hashlib

from .providers.loader import to_png_bytes
from .providers.vision import HeuristicVision
from .schemas import SLOT_ORDER, DecomposeRequest, DecomposeResponse, GarmentItem
from .trace import Tracer

MIN_CONFIDENCE = 0.3
MULTI_ALLOWED = {"accessories"}  # các danh mục được phép xuất hiện nhiều lần
CROP_PAD = 0.03


def normalize(items: list[GarmentItem]) -> list[GarmentItem]:
    """Bỏ món độ tin cậy thấp, mỗi danh mục giữ 1 món (trừ phụ kiện), sắp theo SLOT_ORDER, đặt lại id."""
    items = [i for i in items if i.confidence >= MIN_CONFIDENCE]
    best: dict[str, GarmentItem] = {}
    extra: list[GarmentItem] = []
    for it in sorted(items, key=lambda i: -i.confidence):
        if it.category in MULTI_ALLOWED:
            extra.append(it)
        elif it.category not in best:
            best[it.category] = it
    # Có đầm thì không thể có thêm áo + quần riêng (thường là nhận nhầm)
    if "dresses" in best and "tops" in best and "bottoms" in best:
        if best["dresses"].confidence >= min(best["tops"].confidence, best["bottoms"].confidence):
            best.pop("tops"), best.pop("bottoms")
        else:
            best.pop("dresses")
    out = sorted([*best.values(), *extra], key=lambda i: SLOT_ORDER.index(i.category))
    for n, it in enumerate(out):
        it.id = f"{it.category}_{n}"
    return out


class DecomposeService:
    def __init__(self, vision, loader, storage, bg_remover, settings):
        self.vision = vision
        self.fallback = HeuristicVision()
        self.loader = loader
        self.storage = storage
        self.bg_remover = bg_remover
        self.settings = settings

    async def run(self, req: DecomposeRequest, request_id: str | None = None) -> DecomposeResponse:
        tr = Tracer("decompose", request_id)
        async with tr.step("load_image") as s:
            img = await self.loader.load(req.image_url)
            s["size"] = f"{img.width}x{img.height}"

        provider = self.vision.name
        try:
            async with tr.step("vision", provider=provider) as s:
                items = await self.vision.decompose(img, req.gender)
                s["n"] = len(items)
        except Exception:
            if self.vision.name == self.fallback.name:
                raise
            provider = f"{self.fallback.name}(fallback)"
            async with tr.step("vision_fallback", provider=self.fallback.name) as s:
                items = await self.fallback.decompose(img, req.gender)
                s["n"] = len(items)

        with tr.sync_step("normalize") as s:
            items = normalize(items)
            s["n"] = len(items)
            s["categories"] = ",".join(i.category for i in items)

        async with tr.step("crop_items") as s:
            src_hash = hashlib.sha1(req.image_url.encode()).hexdigest()[:12]
            rgb = img.convert("RGB")

            async def crop(it: GarmentItem) -> None:
                if not it.bbox:
                    return
                x0, y0, x1, y1 = it.bbox
                box = (
                    int(max(0, x0 - CROP_PAD) * img.width),
                    int(max(0, y0 - CROP_PAD) * img.height),
                    int(min(1, x1 + CROP_PAD) * img.width),
                    int(min(1, y1 + CROP_PAD) * img.height),
                )
                if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                    return
                piece = await asyncio.to_thread(self.bg_remover.remove, rgb.crop(box))
                it.image_url = await self.storage.put(f"crops/{src_hash}/{it.id}.png", to_png_bytes(piece))

            await asyncio.gather(*(crop(i) for i in items))
            s["cropped"] = sum(1 for i in items if i.image_url)

        return DecomposeResponse(
            source_image_url=req.image_url,
            items=items,
            provider=provider,
            latency_ms=tr.elapsed_ms,
            trace=tr.steps if self.settings.debug_trace else None,
        )
