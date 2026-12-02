"""C8 — Render bộ đồ lên hình nhân. Mỗi provider nhận (ảnh hình nhân, [(slot, ảnh món)]) → bytes PNG/JPEG.

Chuỗi provider đọc từ RENDER_PROVIDERS (vd "nano_banana,fashn"): render_service thử lần lượt,
provider nào lỗi/timeout thì sang provider kế; hết chuỗi thì trả flat-lay (Overview §4.3).

- local       : ghép ảnh bằng Pillow. Không phải try-on thật — chỉ để dev/test luồng, 0 đồng.
- nano_banana : Gemini image model, 1 lần gọi mặc cả bộ (kể cả giày, phụ kiện). Hướng chính.
- fashn       : FASHN try-on, mỗi lần 1 món áo/quần/váy → gọi nối tiếp. Không mặc giày/túi.
"""

from __future__ import annotations

import asyncio
import base64
import io

import httpx
from PIL import Image, ImageChops, ImageDraw

from ..config import OutfitSettings
from .loader import to_jpeg_bytes, to_png_bytes


def figure_bbox(img: Image.Image) -> tuple[int, int, int, int]:
    """Khung bao người/hình nhân: pixel khác màu góc ảnh."""
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((2, 2)))
    mask = ImageChops.difference(rgb, bg).convert("L").point(lambda v: 255 if v > 12 else 0)
    return mask.getbbox() or (0, 0, *img.size)


# Vùng đặt từng slot, tính theo tỉ lệ khung người (x0, y0, x1, y1)
REGIONS: dict[str, tuple[float, float, float, float]] = {
    "outerwear": (0.02, 0.15, 0.98, 0.50),
    "tops": (0.12, 0.15, 0.88, 0.48),
    "dresses": (0.10, 0.15, 0.90, 0.78),
    "bottoms": (0.18, 0.46, 0.82, 0.93),
    "shoes": (0.15, 0.92, 0.85, 1.00),
    "bags": (0.70, 0.40, 1.00, 0.60),
    "accessories": (0.30, 0.00, 0.70, 0.10),
}
PASTE_ORDER = ["bottoms", "dresses", "shoes", "tops", "outerwear", "bags", "accessories"]


class LocalCompositeRender:
    name = "local"

    def available(self) -> bool:
        return True

    async def render(self, mannequin: Image.Image, garments: list[tuple[str, Image.Image]]) -> bytes:
        return await asyncio.to_thread(self._render, mannequin, garments)

    def _render(self, mannequin: Image.Image, garments: list[tuple[str, Image.Image]]) -> bytes:
        canvas = mannequin.convert("RGBA").copy()
        fx0, fy0, fx1, fy1 = figure_bbox(canvas)
        fw, fh = fx1 - fx0, fy1 - fy0
        by_slot = dict(garments)
        for slot in PASTE_ORDER:
            g = by_slot.get(slot)
            if g is None:
                continue
            rx0, ry0, rx1, ry1 = REGIONS[slot]
            box = (int(fx0 + rx0 * fw), int(fy0 + ry0 * fh), int(fx0 + rx1 * fw), int(fy0 + ry1 * fh))
            bw, bh = max(1, box[2] - box[0]), max(1, box[3] - box[1])
            piece = g.convert("RGBA").copy()
            bb = piece.getchannel("A").getbbox()
            if bb:
                piece = piece.crop(bb)
            piece.thumbnail((bw, bh))
            ox = box[0] + (bw - piece.width) // 2
            oy = box[1] + (bh - piece.height) // 2
            canvas.alpha_composite(piece, (ox, oy))
        d = ImageDraw.Draw(canvas)
        d.text((10, canvas.height - 20), "LOCAL MOCK RENDER - not AI try-on", fill=(90, 90, 90, 255))
        return to_png_bytes(canvas.convert("RGB"))


NANO_PROMPT = """Image 1 is a faceless studio mannequin. The next images are clothing items: {slots}.
Dress the mannequin in ALL of these items at once.
- Keep the mannequin's pose, body shape, proportions, framing and the neutral background unchanged.
- Preserve each item's exact color, pattern, logo and texture. Do not invent extra items.
- Full body, front view, soft studio light. No face, no text, no watermark."""


class NanoBananaRender:
    name = "nano_banana"

    def __init__(self, s: OutfitSettings):
        self.s = s
        self._client = None

    def available(self) -> bool:
        return bool(self.s.gemini_api_key and self.s.gemini_image_model)

    def _c(self):
        if self._client is None:
            from app.providers.api_keys import build_gemini_client

            self._client = build_gemini_client(self.s.gemini_api_key)
        return self._client

    async def render(self, mannequin: Image.Image, garments: list[tuple[str, Image.Image]]) -> bytes:
        from google.genai import types

        parts = [types.Part.from_bytes(data=to_jpeg_bytes(mannequin), mime_type="image/jpeg")]
        for _, g in garments:
            flat = Image.new("RGB", g.size, (255, 255, 255))
            flat.paste(g.convert("RGBA"), mask=g.convert("RGBA").getchannel("A"))
            parts.append(types.Part.from_bytes(data=to_jpeg_bytes(flat), mime_type="image/jpeg"))
        prompt = NANO_PROMPT.format(slots=", ".join(s for s, _ in garments))
        return await self.generate_image([prompt, *parts])

    async def generate_image(self, contents: list) -> bytes:
        from google.genai import types

        resp = await self._c().aio.models.generate_content(
            model=self.s.gemini_image_model,
            contents=contents,
            config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
        )
        for cand in resp.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    return part.inline_data.data
        raise RuntimeError("Nano Banana không trả ảnh (có thể bị chặn an toàn hoặc hết quota)")


FASHN_CATEGORY = {"tops": "tops", "outerwear": "tops", "bottoms": "bottoms", "dresses": "one-pieces"}
FASHN_ORDER = ["dresses", "bottoms", "tops", "outerwear"]


class FashnRender:
    """Kiểm tra lại endpoint/field theo docs FASHN hiện hành trước khi bật (docs.fashn.ai)."""

    name = "fashn"
    BASE = "https://api.fashn.ai/v1"

    def __init__(self, s: OutfitSettings):
        self.s = s

    def available(self) -> bool:
        return bool(self.s.fashn_api_key)

    @staticmethod
    def _data_url(img: Image.Image) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(to_jpeg_bytes(img)).decode()

    async def render(self, mannequin: Image.Image, garments: list[tuple[str, Image.Image]]) -> bytes:
        headers = {"Authorization": f"Bearer {self.s.fashn_api_key}"}
        current = mannequin.convert("RGB")
        by_slot = dict(garments)
        todo = [s for s in FASHN_ORDER if s in by_slot]
        if not todo:
            raise RuntimeError("FASHN chỉ mặc được áo/quần/váy — combo không có món nào như vậy")
        async with httpx.AsyncClient(timeout=30, headers=headers) as c:
            for slot in todo:
                r = await c.post(
                    f"{self.BASE}/run",
                    json={
                        "model_name": self.s.fashn_model,
                        "inputs": {
                            "model_image": self._data_url(current),
                            "garment_image": self._data_url(by_slot[slot]),
                            "category": FASHN_CATEGORY[slot],
                        },
                    },
                )
                r.raise_for_status()
                pred_id = r.json()["id"]
                while True:
                    await asyncio.sleep(1.5)
                    st = (await c.get(f"{self.BASE}/status/{pred_id}")).json()
                    if st.get("status") == "completed":
                        out_url = st["output"][0]
                        break
                    if st.get("status") in ("failed", "canceled"):
                        raise RuntimeError(f"FASHN lỗi: {st.get('error')}")
                img_bytes = (await c.get(out_url)).content
                current = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        return to_jpeg_bytes(current)


def build_render_chain(s: OutfitSettings) -> list:
    table = {"local": LocalCompositeRender, "nano_banana": lambda: NanoBananaRender(s), "fashn": lambda: FashnRender(s)}
    chain = []
    for name in s.render_chain:
        if name not in table:
            raise RuntimeError(f"RENDER_PROVIDERS có giá trị lạ: {name}")
        chain.append(table[name]())
    return chain
