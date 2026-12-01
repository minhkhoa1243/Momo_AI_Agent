"""Extract a marketplace garment as an RGBA asset for the Studio stage."""

from __future__ import annotations

import asyncio
import hashlib

from PIL import Image

from .ports import BackgroundRemover, Storage
from .providers.loader import HttpImageLoader, pixels, to_png_bytes


def _trim_alpha(image: Image.Image) -> Image.Image | None:
    alpha = image.getchannel("A")
    counts = alpha.histogram()
    if sum(counts[:32]) < image.width * image.height * 0.02 or not sum(counts[128:]):
        return None
    box = alpha.point(lambda level: 255 if level >= 32 else 0).getbbox()
    return image.crop(box) if box else None


def _foreground_mask(image: Image.Image) -> Image.Image | None:
    sample = image.convert("RGB")
    sample.thumbnail((448, 448))
    width, height = sample.size
    size = width * height
    # The light, near-neutral area inside a listing is often bounded by saturated ad artwork.
    foreground = bytearray(int(min(rgb) < 220 or max(rgb) - min(rgb) > 32) for rgb in pixels(sample))
    if foreground.count(0) < size * 0.28:
        return None

    best: list[int] = []
    best_score = 0.0
    for start, active in enumerate(foreground):
        if not active:
            continue
        foreground[start] = 0
        region = [start]
        left, right, top, bottom = width, 0, height, 0
        center_count = 0
        for index in region:
            y, x = divmod(index, width)
            left, right = min(left, x), max(right, x)
            top, bottom = min(top, y), max(bottom, y)
            if width * 0.30 <= x < width * 0.70 and height * 0.25 <= y < height * 0.78:
                center_count += 1
            neighbors = (
                index - 1 if x else -1,
                index + 1 if x + 1 < width else -1,
                index - width if y else -1,
                index + width if y + 1 < height else -1,
            )
            for adjacent in neighbors:
                if adjacent >= 0 and foreground[adjacent]:
                    foreground[adjacent] = 0
                    region.append(adjacent)

        area = len(region)
        span_x, span_y = right - left + 1, bottom - top + 1
        touches_edge = left == 0 or top == 0 or right == width - 1 or bottom == height - 1
        surrounds_image = span_x > width * 0.85 and span_y > height * 0.85
        if touches_edge or surrounds_image or area < size * 0.025 or center_count < area * 0.20:
            continue
        if span_x < width * 0.13 or span_y < height * 0.13 or area < span_x * span_y * 0.28:
            continue
        score = area + 2 * center_count
        if score > best_score:
            best, best_score = region, score

    if not best:
        return None
    mask = bytearray(size)
    for index in best:
        mask[index] = 255
    return Image.frombytes("L", sample.size, bytes(mask)).resize(image.size, Image.Resampling.BILINEAR)


def cut_out_product(image: Image.Image, bg_remover: BackgroundRemover) -> Image.Image | None:
    rgba = image.convert("RGBA")
    original_cutout = _trim_alpha(rgba)
    if original_cutout is not None:
        return original_cutout
    if bg_remover.name != "none":
        result = _trim_alpha(bg_remover.remove(image).convert("RGBA"))
        if result is not None:
            return result
    mask = _foreground_mask(rgba)
    if mask is None:
        return None
    rgba.putalpha(mask)
    return _trim_alpha(rgba)


class ProductCutoutService:
    def __init__(self, loader: HttpImageLoader, storage: Storage, bg_remover: BackgroundRemover):
        self.loader = loader
        self.storage = storage
        self.bg_remover = bg_remover

    async def run(self, image_url: str) -> str | None:
        digest = hashlib.sha256(image_url.encode()).hexdigest()[:32]
        path = f"product-cutouts/v1-{self.bg_remover.name}-{digest}.png"
        if await self.storage.exists(path):
            return self.storage.public_url(path)
        image = await self.loader.load_public(image_url)
        cutout = await asyncio.to_thread(cut_out_product, image, self.bg_remover)
        if cutout is None:
            return None
        data = await asyncio.to_thread(to_png_bytes, cutout)
        return await self.storage.put(path, data)
