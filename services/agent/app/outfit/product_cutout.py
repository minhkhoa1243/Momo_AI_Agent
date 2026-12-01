"""Extract a marketplace garment as an RGBA asset for the Studio stage."""

from __future__ import annotations

import asyncio
import hashlib
from collections import deque

from PIL import Image, ImageFilter

from .ports import BackgroundRemover, Storage
from .providers.loader import HttpImageLoader, pixels, to_png_bytes

_PLACEHOLDER_HOSTS = ("placehold.co", "via.placeholder.com", "dummyimage.com")


def _trim_alpha(image: Image.Image) -> Image.Image | None:
    alpha = image.getchannel("A")
    counts = alpha.histogram()
    if sum(counts[:32]) < image.width * image.height * 0.02 or not sum(counts[128:]):
        return None
    box = alpha.point(lambda level: 255 if level >= 32 else 0).getbbox()
    return image.crop(box) if box else None


def _is_low_quality_rgb(image: Image.Image) -> bool:
    """Reject tiny low-resolution thumbnails or extreme banner aspect ratios."""
    w, h = image.size
    if min(w, h) < 120:
        return True
    ratio = max(w / max(1, h), h / max(1, w))
    return ratio > 4.2


def _trim_letterbox(image: Image.Image) -> Image.Image:
    """Strip solid black, white, or uniform letterbox bars on top/bottom/left/right."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w < 32 or h < 32:
        return image
    px = rgb.load()
    assert px is not None

    def _row_uniform(y: int) -> bool:
        step = max(1, w // 40)
        samples = [px[x, y] for x in range(0, w, step)]
        r0, g0, b0 = samples[0]
        return all(abs(r - r0) + abs(g - g0) + abs(b - b0) <= 28 for r, g, b in samples)

    def _col_uniform(x: int, top: int, bottom: int) -> bool:
        step = max(1, (bottom - top) // 40)
        samples = [px[x, y] for y in range(top, bottom, step)]
        r0, g0, b0 = samples[0]
        return all(abs(r - r0) + abs(g - g0) + abs(b - b0) <= 28 for r, g, b in samples)

    top, bottom = 0, h
    max_trim_y = int(h * 0.28)
    while top < max_trim_y and _row_uniform(top):
        top += 1
    while h - bottom < max_trim_y and bottom > top + 32 and _row_uniform(bottom - 1):
        bottom -= 1

    left, right = 0, w
    max_trim_x = int(w * 0.28)
    while left < max_trim_x and _col_uniform(left, top, bottom):
        left += 1
    while w - right < max_trim_x and right > left + 32 and _col_uniform(right - 1, top, bottom):
        right -= 1

    if left > 0 or top > 0 or right < w or bottom < h:
        return image.crop((left, top, right, bottom))
    return image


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


def _border_flood_mask(image: Image.Image) -> Image.Image | None:
    """Remove uniform light/studio/solid backgrounds connected to the outer border via BFS flood-fill."""
    sample = image.convert("RGB")
    sample.thumbnail((384, 384))
    w, h = sample.size
    size = w * h
    rgb_list = list(pixels(sample))

    # Estimate background color from the 4 corners + edge midpoints
    border_seeds = [
        0,
        w - 1,
        (h - 1) * w,
        h * w - 1,
        w // 2,
        (h - 1) * w + w // 2,
        (h // 2) * w,
        (h // 2) * w + w - 1,
    ]
    border_colors = [rgb_list[i] for i in border_seeds]
    bg_r = sorted(c[0] for c in border_colors)[len(border_colors) // 2]
    bg_g = sorted(c[1] for c in border_colors)[len(border_colors) // 2]
    bg_b = sorted(c[2] for c in border_colors)[len(border_colors) // 2]

    # Require at least 5 of 8 border samples to agree with the median background color (not a busy photo)
    agree = sum(1 for r, g, b in border_colors if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) <= 45)
    if agree < 5:
        return None

    visited = bytearray(size)
    bg_mask = bytearray(size)
    q: deque[int] = deque()

    def _is_bg(idx: int) -> bool:
        r, g, b = rgb_list[idx]
        return abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) <= 52

    for x in range(w):
        for idx in (x, (h - 1) * w + x):
            if not visited[idx] and _is_bg(idx):
                visited[idx] = 1
                bg_mask[idx] = 1
                q.append(idx)
    for y in range(h):
        for idx in (y * w, y * w + w - 1):
            if not visited[idx] and _is_bg(idx):
                visited[idx] = 1
                bg_mask[idx] = 1
                q.append(idx)

    while q:
        idx = q.popleft()
        y, x = divmod(idx, w)
        if x > 0 and not visited[idx - 1] and _is_bg(idx - 1):
            visited[idx - 1] = 1
            bg_mask[idx - 1] = 1
            q.append(idx - 1)
        if x + 1 < w and not visited[idx + 1] and _is_bg(idx + 1):
            visited[idx + 1] = 1
            bg_mask[idx + 1] = 1
            q.append(idx + 1)
        if y > 0 and not visited[idx - w] and _is_bg(idx - w):
            visited[idx - w] = 1
            bg_mask[idx - w] = 1
            q.append(idx - w)
        if y + 1 < h and not visited[idx + w] and _is_bg(idx + w):
            visited[idx + w] = 1
            bg_mask[idx + w] = 1
            q.append(idx + w)

    bg_count = bg_mask.count(1)
    fg_count = size - bg_count
    # Must remove a meaningful background (15%..92%) so solid-color images or busy scenes are rejected cleanly
    if bg_count < size * 0.15 or fg_count < size * 0.08:
        return None

    alpha_bytes = bytes(0 if b else 255 for b in bg_mask)
    mask = Image.frombytes("L", sample.size, alpha_bytes).filter(ImageFilter.GaussianBlur(radius=0.7))
    return mask.resize(image.size, Image.Resampling.BILINEAR)


def cut_out_product(image: Image.Image, bg_remover: BackgroundRemover) -> Image.Image | None:
    rgba = image.convert("RGBA")
    original_cutout = _trim_alpha(rgba)
    if original_cutout is not None:
        return original_cutout
    if _is_low_quality_rgb(rgba):
        return None

    cleaned = _trim_letterbox(rgba)
    if bg_remover.name != "none":
        result = _trim_alpha(bg_remover.remove(cleaned).convert("RGBA"))
        if result is not None:
            return result

    mask = _foreground_mask(cleaned) or _border_flood_mask(cleaned)
    if mask is None:
        return None
    cleaned = cleaned.convert("RGBA")
    cleaned.putalpha(mask)
    return _trim_alpha(cleaned)


class ProductCutoutService:
    def __init__(self, loader: HttpImageLoader, storage: Storage, bg_remover: BackgroundRemover):
        self.loader = loader
        self.storage = storage
        self.bg_remover = bg_remover

    async def run(self, image_url: str) -> str | None:
        lower_url = image_url.lower()
        if any(host in lower_url for host in _PLACEHOLDER_HOSTS):
            return None
        digest = hashlib.sha256(image_url.encode()).hexdigest()[:32]
        path = f"product-cutouts/v2-{self.bg_remover.name}-{digest}.png"
        if await self.storage.exists(path):
            return self.storage.public_url(path)
        image = await self.loader.load_public(image_url)
        cutout = await asyncio.to_thread(cut_out_product, image, self.bg_remover)
        if cutout is None:
            return None
        data = await asyncio.to_thread(to_png_bytes, cutout)
        return await self.storage.put(path, data)
