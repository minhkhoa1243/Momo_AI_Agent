"""Pipeline phụ — Ảnh ghép flat-lay (C7). Mục tiêu < 3 giây / combo, 0 đồng.

Lưới 2 cột theo SLOT_ORDER, mỗi ô 1 món + nhãn giá ("Giữ lại" cho món khóa, "Đã có" cho đồ trong tủ),
dòng cuối là tổng tiền phải mua thêm. Ảnh nào tải lỗi/timeout thì vẽ placeholder đúng màu — flat-lay
không bao giờ fail, vì nó là phương án dự phòng cuối cùng của render.
Cache theo combo.id: cùng combo không vẽ lại.
"""

from __future__ import annotations

import asyncio
import hashlib
import math

from PIL import Image, ImageDraw

from .assets import draw_product
from .fonts import get_font, text_for
from .providers.loader import to_png_bytes
from .schemas import SLOT_ORDER, Combo, ComboItem

CANVAS = 900
BG = (247, 245, 242)
CAPTION_H = 70
IMAGE_TIMEOUT_S = 2.0


def flatlay_path(combo_id: str) -> str:
    # v2 uses the purchase-only total; v1 previews could include locked items.
    name = hashlib.sha256(combo_id.encode()).hexdigest()[:24]
    return f"flatlays/v2/{name}.png"


def fmt_vnd(v: int) -> str:
    return f"{v:,}".replace(",", ".") + "đ"


def item_label(it: ComboItem) -> str:
    if it.owned:
        return "Đã có"
    if it.product:
        return fmt_vnd(it.product.price) + (" (đã chọn)" if it.locked else "")
    return "Giữ lại" if it.locked else ""


class FlatlayService:
    def __init__(self, loader, storage):
        self.loader = loader
        self.storage = storage

    async def _image(self, it: ComboItem) -> Image.Image:
        url = it.image_url
        if url:
            try:
                return await asyncio.wait_for(self.loader.load(url), IMAGE_TIMEOUT_S)
            except Exception:
                pass
        return draw_product(it.slot, it.color)

    async def build(self, combo: Combo, force: bool = False) -> str:
        path = flatlay_path(combo.id)
        if not force and await self.storage.exists(path):
            return self.storage.public_url(path)
        items = sorted(combo.items, key=lambda i: SLOT_ORDER.index(i.slot))
        images = await asyncio.gather(*(self._image(i) for i in items))
        png = await asyncio.to_thread(self._draw, combo, items, images)
        return await self.storage.put(path, png)

    @staticmethod
    def _draw(combo: Combo, items: list[ComboItem], images: list[Image.Image]) -> bytes:
        canvas = Image.new("RGB", (CANVAS, CANVAS), BG)
        d = ImageDraw.Draw(canvas)
        font, ok = get_font(22)
        big, _ = get_font(30)
        cols = 2 if len(items) > 1 else 1
        rows = max(1, math.ceil(len(items) / cols))
        cell_w, cell_h = CANVAS // cols, (CANVAS - CAPTION_H) // rows
        for n, (it, img) in enumerate(zip(items, images, strict=True)):
            r, c = divmod(n, cols)
            x0, y0 = c * cell_w, r * cell_h
            pad = 18
            piece = img.convert("RGBA")
            piece.thumbnail((cell_w - 2 * pad, cell_h - 2 * pad - 22))
            ox = x0 + (cell_w - piece.width) // 2
            oy = y0 + pad + (cell_h - 2 * pad - 22 - piece.height) // 2
            canvas.paste(piece, (ox, oy), piece)
            d.text((x0 + pad, y0 + cell_h - pad - 22), text_for(ok, item_label(it)), fill=(40, 40, 40), font=font)
        d.line((0, CANVAS - CAPTION_H, CANVAS, CANVAS - CAPTION_H), fill=(220, 215, 210), width=2)
        d.text(
            (20, CANVAS - CAPTION_H + 18),
            text_for(ok, f"Mua thêm: {fmt_vnd(combo.total_price)}"),
            fill=(20, 20, 20),
            font=big,
        )
        return to_png_bytes(canvas)
