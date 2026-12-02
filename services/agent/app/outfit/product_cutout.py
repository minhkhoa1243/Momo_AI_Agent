"""Extract a marketplace garment as a clean solo RGBA asset for Style Studio Shuffle (v4).

Handles real-world Vietnamese e-commerce & local-brand catalog challenges cleanly and fast:
1. Auto-upgrades low-res Tiki CDN thumbnails (`/cache/280x280/` -> `/cache/750x750/`) before cutout.
2. Fast 256px-grid shadow-aware & white-garment-safe flood-fill + single-garment component filter
   (strips corner promo badges like "100% CHÍNH HÃNG" / "7 NGÀY ĐỔI HÀNG" and soft floor shadows)
   plus edge matte decontamination so dark garments have zero white halo on warm Studio backdrops.
3. Strict quality gates that reject:
   - unremoved rectangular photos / colored studio walls (`rectangular_background`),
   - human model headshots / waist-down hands-on-hips shots (`human_model_detected`),
   - diagonal multi-shirt fan stacks (`asymmetric_multipack_or_pose`),
   - multi-item grids (`multiple_garments_detected`).
4. Accurate single-vs-pair shoe profile analysis (`render_as_pair`) so sleek side-profile loafers
   render as a matched pair while 2-shoe photos never duplicate into 4 shoes.
5. Fast-first single-image short-circuit (skips downloading gallery images 1..3 when image 0 is already
   clean), cached image-model availability checks, batch processing, and persistent write-back of
   `cutout_url` / `studio_ready` / `render_as_pair` to `CatalogRepository`.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import re
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageFilter, ImageOps
from pydantic import BaseModel, Field

from app.providers.database import normalize_vi

from .ports import BackgroundRemover, Storage
from .providers.loader import HttpImageLoader, pixels, to_jpeg_bytes, to_png_bytes

log = logging.getLogger("outfit.cutout")

CUTOUT_CACHE_VERSION = "v4"
CUTOUT_URL_MARKER = f"/product-cutouts/{CUTOUT_CACHE_VERSION}-"

_PLACEHOLDER_HOSTS = ("placehold.co", "via.placeholder.com", "dummyimage.com")
_CLOTHING_SYMMETRIC_SLOTS = frozenset({"tops", "outerwear", "bottoms", "dresses", "top", "outer", "bottom"})
_TIKI_THUMB_RE = re.compile(r"(https?://salt\.tikicdn\.com/)cache/\d+x\d+/(ts/product/)", re.IGNORECASE)
_SKIN_ADJACENT_COLOR_TOKENS = (
    " be ",
    " mau be ",
    " beige ",
    " kem ",
    " cream ",
    " nau ",
    " brown ",
    " tan ",
    " camel ",
    " nude ",
    " cam ",
    " orange ",
    " hong ",
    " pink ",
    " da bo ",
    " da lon ",
    " mocha ",
    " caramel ",
    " peach ",
    " apricot ",
    " khaki ",
    " kaki ",
)


def is_current_cutout_url(url: str | None) -> bool:
    """Return True only for verified v4 cutouts (invalidating legacy v3 rectangular/halo cutouts)."""
    return isinstance(url, str) and CUTOUT_URL_MARKER in url


def upgrade_product_image_url(url: str) -> str:
    """Upgrade tiny 280x280 Tiki thumbnails to crisp 750x750 product images."""
    return _TIKI_THUMB_RE.sub(r"\1cache/750x750/\2", url.strip())


@dataclass
class CutoutQuality:
    is_valid: bool
    is_single_garment: bool
    symmetry_iou: float
    component_count: int
    render_as_pair: bool | None = None
    confidence: float = 0.0
    reason: str = "ok"


@dataclass
class CutoutOutcome:
    image_url: str | None
    render_as_pair: bool | None = None
    quality: str = "cv_clean"


class _GeminiCutoutAudit(BaseModel):
    best_index: int = Field(
        default=-1,
        description=(
            "0-based index of the candidate image showing ONE single, unfolded, front-facing garment "
            "with NO human model, NO promo badges/watermarks, and NO multi-shirt stack. Set -1 if none qualify."
        ),
    )
    has_human_model: bool = Field(
        default=False,
        description="True if the best candidate image shows a person/face/arms/hands/legs wearing the item.",
    )
    is_multipack_or_stack: bool = Field(
        default=False,
        description="True if the image shows 2+ garments stacked/fanned out or a full 2-piece outfit set.",
    )
    is_folded_or_packaged: bool = Field(
        default=False,
        description="True if the garment is folded into a rectangle/package instead of hanging open.",
    )
    shoe_count: int = Field(
        default=1,
        ge=1,
        le=4,
        description="For footwear: 1 if a single shoe is shown, 2 if a pair of two shoes is shown.",
    )
    primary_garment_description: str = Field(
        default="",
        description="Short English description of the single primary garment (color, material, cut).",
    )


_AUDIT_SYSTEM_PROMPT = """You are a studio flat-lay quality controller for a virtual outfit paper-doll stage.
Inspect the candidate product photos and select the single cleanest photo for 2D outfit stacking:
- MUST show strictly ONE single garment (for shoes: 1 shoe or 1 pair of 2 shoes) on a plain studio backdrop.
- REJECT cover photos with 2, 3, or 4 stacked/overlapping shirts in multiple colors (`is_multipack_or_stack=true`).
- REJECT photos worn by a human model showing face, head, neck, arms, hands, legs, or a room background (`has_human_model=true`).
- REJECT folded garments in boxes/plastic (`is_folded_or_packaged=true`).
- Prefer ghost-mannequin or flat-lay packshot images over lifestyle photos.
If a clean solo packshot exists among the candidates, return its 0-based `best_index` and set those flags to false.
If ALL candidates have stacks, models, or folds, set `best_index=-1` and set the appropriate flags to true."""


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
    """
    Strip solid black/colored letterbox bars or marketplace border frames on top/bottom/left/right,
    while preserving natural studio background margins around centered garments!
    """
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w < 32 or h < 32:
        return image
    px = rgb.load()
    assert px is not None

    def _row_uniform(y: int) -> tuple[bool, tuple[int, int, int]]:
        step = max(1, w // 40)
        samples = [px[x, y] for x in range(0, w, step)]
        r0, g0, b0 = samples[0]
        ok = all(abs(r - r0) + abs(g - g0) + abs(b - b0) <= 28 for r, g, b in samples)
        return ok, (r0, g0, b0)

    def _col_uniform(x: int, top: int, bottom: int) -> tuple[bool, tuple[int, int, int]]:
        step = max(1, (bottom - top) // 40)
        samples = [px[x, y] for y in range(top, bottom, step)]
        r0, g0, b0 = samples[0]
        ok = all(abs(r - r0) + abs(g - g0) + abs(b - b0) <= 28 for r, g, b in samples)
        return ok, (r0, g0, b0)

    def _color_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])

    max_trim_y = int(h * 0.28)
    top_scan = 0
    ok0, top_col = _row_uniform(0)
    if ok0:
        while top_scan < max_trim_y:
            ok_y, col_y = _row_uniform(top_scan)
            if not ok_y or _color_dist(col_y, top_col) > 30:
                break
            top_scan += 1
    next_top_ok, next_top_col = _row_uniform(min(h - 1, top_scan))
    top = top_scan if (top_scan > 0 and next_top_ok and _color_dist(next_top_col, top_col) > 30) else 0

    bot_scan = h
    ok_b0, bot_col = _row_uniform(h - 1)
    if ok_b0:
        while h - bot_scan < max_trim_y and bot_scan > top + 32:
            ok_y, col_y = _row_uniform(bot_scan - 1)
            if not ok_y or _color_dist(col_y, bot_col) > 30:
                break
            bot_scan -= 1
    prev_bot_ok, prev_bot_col = _row_uniform(max(top, bot_scan - 1))
    bottom = bot_scan if (bot_scan < h and prev_bot_ok and _color_dist(prev_bot_col, bot_col) > 30) else h

    max_trim_x = int(w * 0.28)
    left_scan = 0
    ok_l0, left_col = _col_uniform(0, top, bottom)
    if ok_l0:
        while left_scan < max_trim_x:
            ok_x, col_x = _col_uniform(left_scan, top, bottom)
            if not ok_x or _color_dist(col_x, left_col) > 30:
                break
            left_scan += 1
    next_left_ok, next_left_col = _col_uniform(min(w - 1, left_scan), top, bottom)
    left = left_scan if (left_scan > 0 and next_left_ok and _color_dist(next_left_col, left_col) > 30) else 0

    right_scan = w
    ok_r0, right_col = _col_uniform(w - 1, top, bottom)
    if ok_r0:
        while w - right_scan < max_trim_x and right_scan > left + 32:
            ok_x, col_x = _col_uniform(right_scan - 1, top, bottom)
            if not ok_x or _color_dist(col_x, right_col) > 30:
                break
            right_scan -= 1
    prev_right_ok, prev_right_col = _col_uniform(max(left, right_scan - 1), top, bottom)
    right = right_scan if (right_scan < w and prev_right_ok and _color_dist(prev_right_col, right_col) > 30) else w

    if left > 0 or top > 0 or right < w or bottom < h:
        return image.crop((left, top, right, bottom))
    return image


def _decontaminate_edges(rgba: Image.Image, bg_rgb: tuple[int, int, int]) -> Image.Image:
    """
    Remove bright white/grey fringe halos from semi-transparent alpha edge pixels so cutouts sit
    naturally against warm cream/slate Studio stages without glowing outlines.
    """
    br, bg, bb = bg_rgb
    if max(br, bg, bb) < 180:
        return rgba
    data = bytearray(rgba.tobytes())
    n = len(data)
    for i in range(0, n, 4):
        a = data[i + 3]
        if a <= 16:
            data[i + 3] = 0
        elif a < 235:
            af = a / 255.0
            inv = 1.0 - af
            denom = max(af, 0.32)
            r = int((data[i] - inv * br) / denom)
            g = int((data[i + 1] - inv * bg) / denom)
            b = int((data[i + 2] - inv * bb) / denom)
            data[i] = 0 if r < 0 else (255 if r > 255 else r)
            data[i + 1] = 0 if g < 0 else (255 if g > 255 else g)
            data[i + 2] = 0 if b < 0 else (255 if b > 255 else b)
    return Image.frombytes("RGBA", rgba.size, bytes(data))


def _foreground_mask(image: Image.Image) -> tuple[Image.Image, tuple[int, int, int]] | None:
    """
    Fast 256px-grid foreground component isolation for non-white garments on bright white cards
    (including marketplace images with corner promo badges like '100% CHÍNH HÃNG' / '7 NGÀY ĐỔI HÀNG').
    """
    sample = image.convert("RGB")
    sample.thumbnail((256, 256))
    width, height = sample.size
    size = width * height
    rgb_list = list(pixels(sample))

    # If the center of the image is white/cream fabric (e.g. white shirt with dark collar/print),
    # skip `_foreground_mask` so `_border_flood_mask` extracts the full white garment intact.
    center_samples = [
        rgb_list[y * width + x]
        for y in range(int(height * 0.30), int(height * 0.70), max(1, height // 16))
        for x in range(int(width * 0.30), int(width * 0.70), max(1, width // 16))
    ]
    center_light_ratio = sum(
        1 for r, g, b in center_samples if min(r, g, b) >= 215 and (max(r, g, b) - min(r, g, b)) <= 26
    ) / max(1, len(center_samples))
    if center_light_ratio >= 0.35:
        return None

    # Non-white garment on a bright white marketplace card with corner badges/frames.
    foreground = bytearray(int(min(rgb) < 222 or max(rgb) - min(rgb) > 28) for rgb in rgb_list)
    if foreground.count(0) < size * 0.24:
        return None

    best: list[int] = []
    best_dims = (0, 0)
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
            if width * 0.24 <= x < width * 0.76 and height * 0.20 <= y < height * 0.82:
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
        surrounds_image = span_x > width * 0.88 and span_y > height * 0.88
        # Relax fill ratio to 0.18 so long-sleeve shirts with outstretched arms pass cleanly!
        if touches_edge or surrounds_image or area < size * 0.025 or center_count < area * 0.18:
            continue
        if span_x < width * 0.13 or span_y < height * 0.13 or area < span_x * span_y * 0.18:
            continue
        score = area + 2.5 * center_count
        if score > best_score:
            best, best_score, best_dims = region, score, (span_x, span_y)

    if not best:
        return None
    # Guard against white shirts where only a dark collar / chest print passed `min(rgb) < 222`:
    # let `_border_flood_mask` extract the full white garment instead of cropping just the collar/logo.
    if (best_dims[0] < width * 0.35 and best_dims[1] < height * 0.35) or len(best) < size * 0.08:
        return None

    mask = bytearray(size)
    for index in best:
        mask[index] = 255
    mask_img = (
        Image.frombytes("L", sample.size, bytes(mask))
        .resize(image.size, Image.Resampling.BILINEAR)
        .filter(ImageFilter.MinFilter(3))
        .filter(ImageFilter.GaussianBlur(radius=0.7))
    )
    return mask_img, (255, 255, 255)


def _border_flood_mask(
    image: Image.Image,
    slot: str | None = None,
) -> tuple[Image.Image, tuple[int, int, int]] | None:
    """
    Fast 256px-grid adaptive background flood-fill:
    - White-garment-safe mode when the centered garment itself is light/white (`#F4F4F0` on `#FFFFFF`).
    - Shadow-aware studio floor/wall sweep when the garment is colored/dark on a white/light backdrop,
      eliminating jagged grey shadow halos around trousers and shoes.
    - Single-garment component retention for non-shoe slots so detached promo badges/logos disappear.
    """
    sample = image.convert("RGB")
    sample.thumbnail((256, 256))
    w, h = sample.size
    size = w * h
    rgb_list = list(pixels(sample))

    border_seeds = [
        0,
        w - 1,
        (h - 1) * w,
        h * w - 1,
        w // 4,
        w // 2,
        (3 * w) // 4,
        (h - 1) * w + w // 4,
        (h - 1) * w + w // 2,
        (h - 1) * w + (3 * w) // 4,
        (h // 4) * w,
        (h // 2) * w,
        ((3 * h) // 4) * w,
        (h // 4) * w + w - 1,
        (h // 2) * w + w - 1,
        ((3 * h) // 4) * w + w - 1,
    ]
    border_colors = [rgb_list[i] for i in border_seeds]
    mid = len(border_colors) // 2
    bg_r = sorted(c[0] for c in border_colors)[mid]
    bg_g = sorted(c[1] for c in border_colors)[mid]
    bg_b = sorted(c[2] for c in border_colors)[mid]
    bg_rgb = (bg_r, bg_g, bg_b)

    # Check if the centered garment is white/cream so we never eat white fabric.
    center_samples = [
        rgb_list[y * w + x]
        for y in range(int(h * 0.30), int(h * 0.70), max(1, h // 16))
        for x in range(int(w * 0.30), int(w * 0.70), max(1, w // 16))
    ]
    center_light_ratio = sum(
        1 for r, g, b in center_samples if min(r, g, b) >= 218 and (max(r, g, b) - min(r, g, b)) <= 24
    ) / max(1, len(center_samples))
    is_light_garment = center_light_ratio >= 0.42
    is_pure_white_bg = bg_r >= 246 and bg_g >= 246 and bg_b >= 246
    is_light_studio_bg = min(bg_r, bg_g, bg_b) >= 218 and (max(bg_r, bg_g, bg_b) - min(bg_r, bg_g, bg_b)) <= 24

    if is_pure_white_bg and is_light_garment:
        global_tol = 14
        step_tol = 9
    elif is_light_studio_bg and not is_light_garment:
        # Colored/dark garment on white/light-grey studio sweep -> remove soft floor/wall shadows too!
        global_tol = 58
        step_tol = 22
    elif min(bg_r, bg_g, bg_b) >= 232:
        global_tol = 28
        step_tol = 16
    else:
        global_tol = 40
        step_tol = 18

    agree = sum(1 for r, g, b in border_colors if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) <= max(global_tol, 36))
    if agree < 10:
        return None

    allow_neutral_shadow = is_light_studio_bg and not is_light_garment

    visited = bytearray(size)
    bg_mask = bytearray(size)
    q: deque[int] = deque()

    def _matches_bg(idx: int, ref_idx: int | None = None) -> bool:
        r, g, b = rgb_list[idx]
        dist = abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b)
        if dist > global_tol:
            if allow_neutral_shadow:
                # Neutral light-grey studio floor shadow near feet/hem
                sat = max(r, g, b) - min(r, g, b)
                if not (sat <= 20 and min(r, g, b) >= 186 and dist <= 135):
                    return False
            else:
                return False
        if ref_idx is not None:
            rr, rg, rb = rgb_list[ref_idx]
            if abs(r - rr) + abs(g - rg) + abs(b - rb) > step_tol:
                return False
        return True

    for x in range(w):
        for idx in (x, (h - 1) * w + x):
            if not visited[idx] and _matches_bg(idx):
                visited[idx] = 1
                bg_mask[idx] = 1
                q.append(idx)
    for y in range(h):
        for idx in (y * w, y * w + w - 1):
            if not visited[idx] and _matches_bg(idx):
                visited[idx] = 1
                bg_mask[idx] = 1
                q.append(idx)

    while q:
        idx = q.popleft()
        y, x = divmod(idx, w)
        for nxt in (
            idx - 1 if x > 0 else -1,
            idx + 1 if x + 1 < w else -1,
            idx - w if y > 0 else -1,
            idx + w if y + 1 < h else -1,
        ):
            if nxt >= 0 and not visited[nxt] and _matches_bg(nxt, idx):
                visited[nxt] = 1
                bg_mask[nxt] = 1
                q.append(nxt)

    bg_count = bg_mask.count(1)
    fg_count = size - bg_count
    if bg_count < size * 0.14 or fg_count < size * 0.05:
        return None

    # Connected components on remaining foreground: keep primary garment (drop promo badges/logos/watermarks!)
    fg = bytearray(0 if b else 1 for b in bg_mask)
    components: list[tuple[float, int, list[int]]] = []
    for start in range(size):
        if not fg[start]:
            continue
        fg[start] = 0
        comp = [start]
        center_hits = 0
        for cur in comp:
            cy, cx = divmod(cur, w)
            if w * 0.22 <= cx < w * 0.78 and h * 0.18 <= cy < h * 0.84:
                center_hits += 1
            for nxt in (
                cur - 1 if cx > 0 else -1,
                cur + 1 if cx + 1 < w else -1,
                cur - w if cy > 0 else -1,
                cur + w if cy + 1 < h else -1,
            ):
                if nxt >= 0 and fg[nxt]:
                    fg[nxt] = 0
                    comp.append(nxt)
        area = len(comp)
        if area >= int(size * 0.012):
            score = area + 2.5 * center_hits
            components.append((score, area, comp))

    if not components:
        return None

    components.sort(key=lambda item: item[0], reverse=True)
    slot_norm = (slot or "").strip().lower()
    keep_mask = bytearray(size)

    if slot_norm in {"shoes", "footwear"}:
        # Keep primary shoe + second shoe if it's a substantial pair component
        largest_area = components[0][1]
        kept = 0
        for _, area, comp in components:
            if kept == 0 or (kept < 2 and area >= max(int(size * 0.025), int(largest_area * 0.30))):
                for i in comp:
                    keep_mask[i] = 255
                kept += 1
    elif slot_norm in _CLOTHING_SYMMETRIC_SLOTS:
        # Strictly keep ONLY the single primary centered garment (strips ALIGRO / Shopee / Tiki promo badges!)
        for i in components[0][2]:
            keep_mask[i] = 255
    else:
        largest_area = components[0][1]
        for _, area, comp in components:
            if area >= max(int(size * 0.02), int(largest_area * 0.22)):
                for i in comp:
                    keep_mask[i] = 255

    mask = (
        Image.frombytes("L", sample.size, bytes(keep_mask))
        .resize(image.size, Image.Resampling.BILINEAR)
        .filter(ImageFilter.MinFilter(3))
        .filter(ImageFilter.GaussianBlur(radius=0.7))
    )
    return mask, bg_rgb


def _is_skin_pixel(r: int, g: int, b: int) -> bool:
    """Conservative RGB + YCbCr human skin-tone classifier (avoids false positives on black/white/navy/grey)."""
    if not (r > 95 and g > 42 and b > 22):
        return False
    mx = max(r, g, b)
    mn = min(r, g, b)
    if mx - mn < 18 or r <= g or r <= b or (r - g) < 12:
        return False
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return 77.0 <= cb <= 127.0 and 133.0 <= cr <= 173.0


def _title_has_skin_adjacent_color(title: str | None) -> bool:
    if not title:
        return False
    padded = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
    return any(tok in padded for tok in _SKIN_ADJACENT_COLOR_TOKENS)


def _detect_human_model_skin(sample: Image.Image, slot_norm: str, title: str | None) -> bool:
    """
    Detect visible human faces, heads, necks, or hands in clothing cutouts (e.g. headshot blouse photos,
    human model outerwear shots, or waist-down trousers with hands in pockets).
    Even for skin-toned fabrics (beige/cream/tan), still catches protruding human heads above shoulders.
    """
    if slot_norm not in _CLOTHING_SYMMETRIC_SLOTS:
        return False
    skin_adj_title = _title_has_skin_adjacent_color(title)
    w, h = sample.size
    px = sample.load()
    assert px is not None

    if slot_norm in {"tops", "outerwear", "dresses", "top", "outer"}:
        # Check upper-center head/neck region (top 24% height, central 48% width)
        y_end = max(8, int(h * 0.24))
        x_start, x_end = int(w * 0.26), int(w * 0.74)
        opaque = 0
        skin = 0
        dark_hair = 0
        for y in range(0, y_end):
            for x in range(x_start, x_end):
                r, g, b, a = px[x, y]
                if a >= 128:
                    opaque += 1
                    if _is_skin_pixel(r, g, b):
                        skin += 1
                    elif r < 75 and g < 75 and b < 75:
                        dark_hair += 1
        if not skin_adj_title and opaque >= 30 and (skin / opaque) >= 0.20:
            return True
        # Even on beige/cream/khaki garments, detect a protruding human head above wider shoulders:
        # narrow top-14% oval (< 40% width) + wide shoulders at 24..42% (>= 62% width) + skin + dark hair/features.
        if opaque >= 30 and (skin / opaque) >= 0.14 and (dark_hair / opaque) >= 0.08:
            top_xs = [x for y in range(0, max(4, int(h * 0.14))) for x in range(w) if px[x, y][3] >= 128]
            sh_xs = [
                x
                for y in range(int(h * 0.24), max(int(h * 0.25), int(h * 0.42)))
                for x in range(w)
                if px[x, y][3] >= 128
            ]
            if top_xs and sh_xs:
                top_span = (max(top_xs) - min(top_xs) + 1) / max(1, w)
                sh_span = (max(sh_xs) - min(sh_xs) + 1) / max(1, w)
                if top_span <= 0.40 and sh_span >= 0.62:
                    return True
        return False

    if slot_norm in {"bottoms", "bottom"}:
        if skin_adj_title:
            return False
        # Check upper 42% (waist, arms, hands tucked in/by pockets)
        y_end = max(10, int(h * 0.42))
        opaque = 0
        skin = 0
        for y in range(0, y_end):
            for x in range(0, w):
                r, g, b, a = px[x, y]
                if a >= 128:
                    opaque += 1
                    if _is_skin_pixel(r, g, b):
                        skin += 1
        return opaque >= 40 and skin >= 16 and (skin / opaque) >= 0.022

    return False


def _detect_folded_or_packaged_top(bin_bytes: bytearray, w: int, h: int, fill_ratio: float) -> bool:
    """
    Detect folded dress-shirt packshots (both upright rectangular folds AND diagonally tilted
    folded shirts like 20-45° flat-lay shirt packages) without hardcoding any brand/title:
    - Computes PCA principal axes of opaque pixels and measures oriented bounding-box fill.
    - Tilted solid rectangles (`tilt >= 13°`, `oriented_fill >= 0.76`) are never hanging tops.
    - Upright boxy rectangles (`oriented_fill >= 0.81`, `fill_ratio >= 0.75`) with opaque upper
      collar center and no sleeve-to-torso narrowing are folded packages, not open shirts.
    """
    xs: list[int] = []
    ys: list[int] = []
    for y in range(h):
        row_off = y * w
        for x in range(w):
            if bin_bytes[row_off + x]:
                xs.append(x)
                ys.append(y)
    n = len(xs)
    if n < 80:
        return False
    mx = sum(xs) / n
    my = sum(ys) / n
    cxx = 0.0
    cyy = 0.0
    cxy = 0.0
    for x, y in zip(xs, ys, strict=True):
        dx = x - mx
        dy = y - my
        cxx += dx * dx
        cyy += dy * dy
        cxy += dx * dy
    theta = 0.5 * math.atan2(2.0 * cxy, cxx - cyy)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    u_min = float("inf")
    u_max = float("-inf")
    v_min = float("inf")
    v_max = float("-inf")
    for x, y in zip(xs, ys, strict=True):
        dx = x - mx
        dy = y - my
        u = dx * cos_t + dy * sin_t
        v = -dx * sin_t + dy * cos_t
        if u < u_min:
            u_min = u
        if u > u_max:
            u_max = u
        if v < v_min:
            v_min = v
        if v > v_max:
            v_max = v
    u_span = max(1.0, u_max - u_min + 1.0)
    v_span = max(1.0, v_max - v_min + 1.0)
    oriented_fill = n / (u_span * v_span)
    oriented_aspect = min(u_span, v_span) / max(u_span, v_span)

    angle_mod90 = abs(math.degrees(theta)) % 90.0
    tilt_from_axis = min(angle_mod90, 90.0 - angle_mod90)

    # Case A: Diagonally tilted folded shirt package (e.g. rotated 15-45° flat-lay dress shirt)
    if tilt_from_axis >= 13.0 and oriented_fill >= 0.76 and oriented_aspect >= 0.48:
        return True

    # Case B: Upright compact folded rectangle (no outstretched sleeves / no deep tank neckline)
    if oriented_fill >= 0.81 and fill_ratio >= 0.75 and oriented_aspect >= 0.55:
        top_y_end = max(4, int(h * 0.16))
        top_x0, top_x1 = int(w * 0.34), max(int(w * 0.35), int(w * 0.66))
        top_cells = max(1, top_y_end * (top_x1 - top_x0))
        top_center_hits = sum(bin_bytes[y * w + x] for y in range(0, top_y_end) for x in range(top_x0, top_x1))
        if (top_center_hits / top_cells) >= 0.55:
            upper_xs = [
                x
                for y in range(int(h * 0.22), max(int(h * 0.23), int(h * 0.45)))
                for x in range(w)
                if bin_bytes[y * w + x]
            ]
            lower_xs = [
                x
                for y in range(int(h * 0.70), max(int(h * 0.71), int(h * 0.90)))
                for x in range(w)
                if bin_bytes[y * w + x]
            ]
            if upper_xs and lower_xs:
                upper_w = max(upper_xs) - min(upper_xs) + 1
                lower_w = max(lower_xs) - min(lower_xs) + 1
                if lower_w >= upper_w * 0.78:
                    return True
    return False


def _detect_bottoms_model_artifacts(sample: Image.Image) -> bool:
    """
    Detect waist-down human model photos on `bottoms` cutouts:
    1) Tucked-in contrasting shirt / sleeve cuffs protruding at the top 16% above the waistband.
    2) Contrasting dress shoes / sneakers still attached below the trouser hems at the bottom 10%.
    Purely color/geometry-based so clean flat-lay trousers/jeans/skirts pass while waist-down
    model photos (even when hands are hidden in pockets) are reliably rejected.
    """
    w, h = sample.size
    if w < 24 or h < 36:
        return False
    px = sample.load()
    assert px is not None

    def _band_pixels(y0: int, y1: int) -> list[tuple[int, int, int, int]]:
        out: list[tuple[int, int, int, int]] = []
        for y in range(max(0, y0), min(h, y1)):
            for x in range(w):
                r, g, b, a = px[x, y]
                if a >= 128:
                    out.append((x, r, g, b))
        return out

    def _median_rgb(pts: list[tuple[int, int, int, int]]) -> tuple[int, int, int]:
        mid = len(pts) // 2
        return (
            sorted(p[1] for p in pts)[mid],
            sorted(p[2] for p in pts)[mid],
            sorted(p[3] for p in pts)[mid],
        )

    mid_pts = _band_pixels(int(h * 0.40), int(h * 0.72))
    if len(mid_pts) < 40:
        return False
    mr, mg, mb = _median_rgb(mid_pts)
    mid_lum = 0.299 * mr + 0.587 * mg + 0.114 * mb

    # 1. Check top 16% for tucked-in shirt / protruding sleeve cuffs above the waistband
    top_pts = _band_pixels(0, max(6, int(h * 0.16)))
    waist_pts = _band_pixels(int(h * 0.18), max(int(h * 0.19), int(h * 0.28)))
    if len(top_pts) >= 20 and len(waist_pts) >= 20:
        top_span = max(p[0] for p in top_pts) - min(p[0] for p in top_pts) + 1
        waist_span = max(p[0] for p in waist_pts) - min(p[0] for p in waist_pts) + 1
        contrast_hits = 0
        bright_shirt_hits = 0
        for _, r, g, b in top_pts:
            dist = abs(r - mr) + abs(g - mg) + abs(b - mb)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if dist >= 145 and abs(lum - mid_lum) >= 42:
                contrast_hits += 1
                if lum >= mid_lum + 45:
                    bright_shirt_hits += 1
        top_contrast_ratio = contrast_hits / len(top_pts)
        top_bright_ratio = bright_shirt_hits / len(top_pts)
        if top_contrast_ratio >= 0.30 and top_span >= waist_span * 1.03:
            return True
        if top_bright_ratio >= 0.42:
            return True

    # 2. Check bottom 10% for shoes attached below the trouser hems
    leg_pts = _band_pixels(int(h * 0.62), int(h * 0.80))
    bot_pts = _band_pixels(int(h * 0.90), h)
    if len(leg_pts) >= 30 and len(bot_pts) >= 16:
        lr, lg, lb = _median_rgb(leg_pts)
        leg_lum = 0.299 * lr + 0.587 * lg + 0.114 * lb
        shoe_hits = 0
        for _, r, g, b in bot_pts:
            dist = abs(r - lr) + abs(g - lg) + abs(b - lb)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if dist >= 115 and abs(lum - leg_lum) >= 38:
                shoe_hits += 1
        if (shoe_hits / len(bot_pts)) >= 0.36:
            return True

    return False


def _shoe_is_two_shoe_pair(bin_bytes: bytearray, w: int, h: int, num_major: int) -> bool:
    """
    Distinguish 2 shoes from 1 single wide side-profile shoe (like a sleek dress loafer).
    - 2+ disconnected major components -> already a pair.
    - 1 wide component -> check for a clear vertical V-shaped valley between two distinct shoe peaks
      (a single side-profile loafer has a continuous sole and single upper hump, NOT two separated peaks!).
    """
    if num_major >= 2:
        return True
    col_heights = [0] * w
    for x in range(w):
        top_y = -1
        bot_y = -1
        for y in range(h):
            if bin_bytes[y * w + x]:
                if top_y == -1:
                    top_y = y
                bot_y = y
        if top_y != -1:
            col_heights[x] = bot_y - top_y + 1

    max_h = max(col_heights) if col_heights else 0
    if max_h < 8:
        return False
    left_peak = max(col_heights[: max(1, int(w * 0.42))], default=0)
    right_peak = max(col_heights[min(w - 1, int(w * 0.58)) :], default=0)
    mid_slice = col_heights[int(w * 0.36) : max(int(w * 0.36) + 1, int(w * 0.64))]
    mid_valley = min(mid_slice, default=max_h)
    return left_peak >= max_h * 0.65 and right_peak >= max_h * 0.65 and mid_valley <= max_h * 0.35


def inspect_cutout_quality(
    cutout: Image.Image,
    slot: str | None = None,
    *,
    title: str | None = None,
) -> CutoutQuality:
    """
    Strict Style Studio paper-doll cutout quality gate:
    - Rejects unremoved rectangular photos & colored studio walls (`rectangular_background`).
    - Rejects human model headshots & waist-down hand/shoe crops (`human_model_detected`).
    - Detects diagonal multi-shirt fan stacks (`asymmetric_multipack_or_pose`).
    - Detects multi-item grids (`multiple_garments_detected`).
    - Accurately sets `render_as_pair` for 1-shoe vs 2-shoe footwear photos.
    """
    sample = cutout.convert("RGBA")
    sample.thumbnail((160, 160))
    w, h = sample.size
    if w < 24 or h < 24:
        return CutoutQuality(False, False, 0.0, 0, reason="too_small")

    alpha = sample.getchannel("A")
    bin_bytes = bytearray(1 if px >= 96 else 0 for px in pixels(alpha))
    total_fg = sum(bin_bytes)
    area = w * h
    if total_fg < area * 0.08:
        return CutoutQuality(False, False, 0.0, 0, reason="empty_alpha")

    # Gate 1: Reject unremoved rectangular photos (e.g. white-bordered model photo whose dark studio
    # background stayed opaque -> opaque_fill ~ 0.96 and symmetry_iou ~ 1.00!)
    fill_ratio = total_fg / max(1, area)
    corner_patch = max(2, min(5, w // 20, h // 20))
    corner_boxes = (
        (0, 0),
        (w - corner_patch, 0),
        (0, h - corner_patch),
        (w - corner_patch, h - corner_patch),
    )
    opaque_corners = 0
    for cx0, cy0 in corner_boxes:
        hits = sum(bin_bytes[y * w + x] for y in range(cy0, cy0 + corner_patch) for x in range(cx0, cx0 + corner_patch))
        if hits >= (corner_patch * corner_patch) * 0.5:
            opaque_corners += 1

    top_edge_fill = sum(bin_bytes[x] for x in range(w)) / max(1, w)
    bot_edge_fill = sum(bin_bytes[(h - 1) * w + x] for x in range(w)) / max(1, w)
    left_edge_fill = sum(bin_bytes[y * w] for y in range(h)) / max(1, h)
    right_edge_fill = sum(bin_bytes[y * w + (w - 1)] for y in range(h)) / max(1, h)
    opaque_edges = sum(1 for e in (top_edge_fill, bot_edge_fill, left_edge_fill, right_edge_fill) if e >= 0.78)

    if fill_ratio >= 0.87 or (fill_ratio >= 0.76 and opaque_corners >= 3) or opaque_edges >= 3:
        return CutoutQuality(False, False, 0.0, 1, reason="rectangular_background")

    # Mirror symmetry IoU
    mirrored = ImageOps.mirror(alpha)
    mir_bytes = bytearray(1 if px >= 96 else 0 for px in pixels(mirrored))
    inter = sum(1 for a, b in zip(bin_bytes, mir_bytes, strict=True) if a and b)
    union = sum(1 for a, b in zip(bin_bytes, mir_bytes, strict=True) if a or b)
    sym_iou = inter / max(1, union)

    # Connected components in alpha
    work = bytearray(bin_bytes)
    comp_sizes: list[int] = []
    for start in range(area):
        if not work[start]:
            continue
        work[start] = 0
        comp = [start]
        for cur in comp:
            cy, cx = divmod(cur, w)
            for nxt in (
                cur - 1 if cx > 0 else -1,
                cur + 1 if cx + 1 < w else -1,
                cur - w if cy > 0 else -1,
                cur + w if cy + 1 < h else -1,
            ):
                if nxt >= 0 and work[nxt]:
                    work[nxt] = 0
                    comp.append(nxt)
        if len(comp) >= total_fg * 0.06:
            comp_sizes.append(len(comp))

    comp_sizes.sort(reverse=True)
    num_major = len(comp_sizes)
    slot_norm = (slot or "").strip().lower()

    if slot_norm in {"shoes", "footwear"}:
        if num_major > 3:
            return CutoutQuality(False, False, sym_iou, num_major, render_as_pair=False, reason="multi_shoe_grid")
        is_pair_photo = _shoe_is_two_shoe_pair(bin_bytes, w, h, num_major)
        return CutoutQuality(
            is_valid=True,
            is_single_garment=True,
            symmetry_iou=round(sym_iou, 3),
            component_count=num_major,
            render_as_pair=not is_pair_photo,
            confidence=0.88,
        )

    if slot_norm in _CLOTHING_SYMMETRIC_SLOTS:
        if num_major >= 2:
            return CutoutQuality(False, False, sym_iou, num_major, reason="multiple_garments_detected")
        if slot_norm in {"tops", "outerwear", "top", "outer"} and _detect_folded_or_packaged_top(
            bin_bytes, w, h, fill_ratio
        ):
            return CutoutQuality(False, False, round(sym_iou, 3), num_major, reason="folded_or_packaged_garment")
        if sym_iou < 0.48:
            return CutoutQuality(False, False, sym_iou, num_major, reason="asymmetric_multipack_or_pose")
        if _detect_human_model_skin(sample, slot_norm, title):
            return CutoutQuality(False, False, round(sym_iou, 3), num_major, reason="human_model_detected")
        if slot_norm in {"bottoms", "bottom"} and _detect_bottoms_model_artifacts(sample):
            return CutoutQuality(False, False, round(sym_iou, 3), num_major, reason="human_model_detected")
        conf = min(0.95, 0.45 + 0.5 * sym_iou)
        return CutoutQuality(True, True, round(sym_iou, 3), num_major, confidence=round(conf, 3))

    return CutoutQuality(
        is_valid=num_major <= 2,
        is_single_garment=num_major <= 1,
        symmetry_iou=round(sym_iou, 3),
        component_count=num_major,
        confidence=0.8 if num_major <= 1 else 0.5,
    )


def cut_out_product(
    image: Image.Image,
    bg_remover: BackgroundRemover,
    *,
    slot: str | None = None,
) -> Image.Image | None:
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

    extracted = _foreground_mask(cleaned) or _border_flood_mask(cleaned, slot=slot)
    if extracted is None:
        return None
    mask, bg_rgb = extracted
    cleaned = cleaned.convert("RGBA")
    cleaned.putalpha(mask)
    cleaned = _decontaminate_edges(cleaned, bg_rgb)
    return _trim_alpha(cleaned)


class ProductCutoutService:
    def __init__(
        self,
        loader: HttpImageLoader,
        storage: Storage,
        bg_remover: BackgroundRemover,
        *,
        llm: Any = None,
        settings: Any = None,
        repo: Any = None,
        key_pool: Any = None,
    ):
        self.loader = loader
        self.storage = storage
        self.bg_remover = bg_remover
        self.llm = llm
        self.settings = settings
        self.repo = repo
        self._key_pool = key_pool if (key_pool is not None and getattr(key_pool, "total_keys", 0) > 0) else None
        self._genai_client: Any = None
        self._image_model_unavailable: bool = False
        self._mem_cache: OrderedDict[str, CutoutOutcome] = OrderedDict()

    def _google_image_keys(self) -> list[str]:
        if self._key_pool is not None:
            return list(self._key_pool.iter_candidate_keys(allow_fallback_when_all_cooled=True))
        if self.settings is None:
            return []
        keys_prop = getattr(self.settings, "all_google_api_keys", None)
        if isinstance(keys_prop, list) and keys_prop:
            return keys_prop
        single = getattr(self.settings, "gemini_api_key", "")
        return [single] if single else []

    def _gemini_image_ready(self) -> bool:
        if self._image_model_unavailable or self.settings is None:
            return False
        if getattr(self.settings, "disable_gemini_api", False):
            return False
        if self._key_pool is not None:
            return self._key_pool.total_keys > 0
        return bool(self._google_image_keys())

    def _get_genai_client(self, key: str | None = None, *, vertexai: bool | None = None) -> Any:
        if key is None and self._genai_client is not None:
            return self._genai_client
        from app.providers.api_keys import build_gemini_client

        use_key = key or self._google_image_keys()[0]
        client = build_gemini_client(use_key, vertexai=vertexai)
        if key is None:
            self._genai_client = client
        return client

    async def _load_best_res(self, url: str) -> Image.Image:
        upgraded = upgrade_product_image_url(url)
        if upgraded != url:
            try:
                return await self.loader.load_public(upgraded)
            except Exception:
                pass
        return await self.loader.load_public(url)

    async def _audit_candidates_with_gemini(
        self,
        images: list[Image.Image],
        *,
        slot: str | None,
        title: str | None,
    ) -> _GeminiCutoutAudit | None:
        if self.llm is None or getattr(self.llm, "name", "local-heuristic") == "local-heuristic":
            return None
        thumbs: list[bytes] = []
        for img in images[:4]:
            t = img.convert("RGB")
            t.thumbnail((448, 448))
            thumbs.append(to_jpeg_bytes(t, quality=85))
        prompt = (
            f"Product title: {title or 'unknown'}\n"
            f"Target outfit slot: {slot or 'garment'}\n"
            f"Candidate image count: {len(thumbs)} (indexed 0..{len(thumbs) - 1})."
        )
        try:
            audit, _ = await asyncio.wait_for(
                self.llm.generate_vision_structured(
                    prompt=prompt,
                    images=thumbs,
                    response_model=_GeminiCutoutAudit,
                    system_instruction=_AUDIT_SYSTEM_PROMPT,
                    temperature=0.0,
                ),
                timeout=4.5,
            )
            return audit
        except Exception as exc:
            log.debug("Gemini cutout vision audit skipped: %s", exc)
            return None

    async def _isolate_single_garment_with_gemini(
        self,
        source_image: Image.Image,
        *,
        slot: str | None,
        description: str,
    ) -> Image.Image | None:
        """
        Use Google AI Studio Gemini Image Generation (`GEMINI_IMAGE_MODEL` / `gemini-2.5-flash-image`)
        to extract ONE single unfolded, upright, front-facing garment onto pure `#FFFFFF` background.
        Caches model unavailability so unavailable/404 image models never stall future shuffles.
        """
        if not self._gemini_image_ready():
            return None
        from app.providers.api_keys import should_retry_aq_in_ai_studio

        configured = (
            getattr(self.settings, "effective_image_model", "")
            or getattr(self.settings, "gemini_image_model", "")
            or ""
        )
        candidate_models = list(
            dict.fromkeys(m for m in (configured, "gemini-3.1-flash-image", "gemini-2.5-flash-image") if m)
        )
        slot_label = (slot or "garment").replace("_", " ")
        desc_clause = f" ({description})" if description else ""
        prompt = (
            f"Extract ONLY ONE single {slot_label}{desc_clause} from this product photo as a clean, flat, "
            "unfolded, upright, front-facing e-commerce packshot centered on a pure solid #FFFFFF white background. "
            "If multiple color variants, a full outfit, or stacked shirts are shown, extract ONLY the single target garment. "
            "Remove all duplicate garments, human body parts (head, neck, arms, hands, legs, shoes), hangers, shadows, "
            "promotional badges, text, and frames. Preserve the exact color, fabric texture, collar, and logo of that item."
        )
        from google.genai import types

        src_rgb = source_image.convert("RGB")
        src_rgb.thumbnail((768, 768))
        part = types.Part.from_bytes(data=to_jpeg_bytes(src_rgb), mime_type="image/jpeg")

        keys_to_try = [None] if self._genai_client is not None else self._google_image_keys()
        not_found_count = 0
        for key in keys_to_try:
            client = self._get_genai_client(key)
            for model_name in candidate_models:
                try:
                    resp = await asyncio.wait_for(
                        client.aio.models.generate_content(
                            model=model_name,
                            contents=[prompt, part],
                            config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
                        ),
                        timeout=18.0,
                    )
                    for cand in resp.candidates or []:
                        for p in (cand.content.parts if cand.content else []) or []:
                            if p.inline_data and p.inline_data.data:
                                if self._key_pool is not None and key is not None:
                                    self._key_pool.mark_success(key)
                                isolated = Image.open(io.BytesIO(p.inline_data.data)).convert("RGBA")
                                return cut_out_product(isolated, self.bg_remover, slot=slot)
                except Exception as exc:
                    if key is not None and should_retry_aq_in_ai_studio(key, exc):
                        try:
                            ai_client = self._get_genai_client(key, vertexai=False)
                            resp = await asyncio.wait_for(
                                ai_client.aio.models.generate_content(
                                    model=model_name,
                                    contents=[prompt, part],
                                    config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
                                ),
                                timeout=18.0,
                            )
                            for cand in resp.candidates or []:
                                for p in (cand.content.parts if cand.content else []) or []:
                                    if p.inline_data and p.inline_data.data:
                                        if self._key_pool is not None:
                                            self._key_pool.mark_success(key)
                                        isolated = Image.open(io.BytesIO(p.inline_data.data)).convert("RGBA")
                                        return cut_out_product(isolated, self.bg_remover, slot=slot)
                        except Exception as retry_exc:
                            exc = retry_exc
                    msg = str(exc)
                    if any(tok in msg for tok in ("404", "NOT_FOUND")):
                        not_found_count += 1
                    elif self._key_pool is not None and key is not None:
                        self._key_pool.mark_failed(key, exc)
                    log.debug("Gemini single-garment isolation skipped (%s): %s", model_name, exc)

        if not_found_count >= len(candidate_models) * max(1, len(keys_to_try)):
            self._image_model_unavailable = True
            log.info("Disabling Gemini image isolation for this process (image model unavailable on API keys).")
        return None

    async def _persist_product_cutout(
        self,
        product_id: str | None,
        cutout_url: str | None,
        render_as_pair: bool | None,
        *,
        studio_ready: bool,
    ) -> None:
        if not product_id or self.repo is None:
            return
        try:
            patch: dict[str, Any] = {
                "studio_ready": studio_ready,
                "cutout_version": CUTOUT_CACHE_VERSION,
            }
            if cutout_url:
                patch["cutout_url"] = cutout_url
            if render_as_pair is not None:
                patch["render_as_pair"] = render_as_pair
            await self.repo.update_product_fields(product_id, attributes_patch=patch)
        except Exception as exc:
            log.debug("Could not persist cutout status for %s: %s", product_id, exc)

    async def run(self, image_url: str) -> str | None:
        """Backward-compatible single-URL cutout entry point."""
        outcome = await self.run_smart(image_url)
        return outcome.image_url

    async def run_smart(
        self,
        image_url: str,
        *,
        candidate_urls: list[str] | None = None,
        slot: str | None = None,
        title: str | None = None,
        product_id: str | None = None,
        fast_only: bool = False,
    ) -> CutoutOutcome:
        from app.connectors.context_enrichment import is_multipack_title, select_clean_gallery_url

        all_urls: list[str] = []
        for u in [image_url, *(candidate_urls or [])]:
            s = str(u).strip()
            if s.startswith(("http://", "https://")) and not any(h in s.lower() for h in _PLACEHOLDER_HOSTS):
                if s not in all_urls:
                    all_urls.append(s)

        if not all_urls:
            return CutoutOutcome(image_url=None, quality="rejected_placeholder")

        preferred = select_clean_gallery_url(all_urls, title or "")
        if preferred and preferred in all_urls and all_urls[0] != preferred:
            all_urls.remove(preferred)
            all_urls.insert(0, preferred)

        cache_sig = "|".join([all_urls[0], *(all_urls[1:4]), slot or "", self.bg_remover.name])
        digest = hashlib.sha256(cache_sig.encode("utf-8")).hexdigest()[:32]
        if digest in self._mem_cache:
            self._mem_cache.move_to_end(digest)
            return self._mem_cache[digest]

        path = f"product-cutouts/{CUTOUT_CACHE_VERSION}-{self.bg_remover.name}-{digest}.png"
        if await self.storage.exists(path) and slot not in {"shoes", "footwear"}:
            cached_url = self.storage.public_url(path)
            out = CutoutOutcome(image_url=cached_url, quality="cached")
            self._mem_cache[digest] = out
            return out

        multipack_hint = is_multipack_title(title or "")
        valid_sources: list[tuple[str, Image.Image]] = []
        cv_candidates: list[tuple[Image.Image, CutoutQuality, Image.Image]] = []
        first_err: Exception | None = None

        # Fast-first short-circuit: try primary URL first; skip downloading gallery images 1..3 if already crisp!
        primary_url = all_urls[0]
        try:
            primary_img = await self._load_best_res(primary_url)
            valid_sources.append((primary_url, primary_img))
            primary_cut = await asyncio.to_thread(cut_out_product, primary_img, self.bg_remover, slot=slot)
            if primary_cut is not None:
                pq = await asyncio.to_thread(inspect_cutout_quality, primary_cut, slot, title=title)
                cv_candidates.append((primary_cut, pq, primary_img))
            else:
                cv_candidates.append((primary_img, CutoutQuality(False, False, 0.0, 0, reason="no_mask"), primary_img))
        except Exception as exc:
            first_err = exc

        primary_clean = (
            bool(cv_candidates)
            and cv_candidates[0][1].is_valid
            and cv_candidates[0][1].is_single_garment
            and not multipack_hint
            and cv_candidates[0][1].confidence >= 0.72
        )

        # Fetch remaining gallery candidates (up to 3 more) ONLY if primary image didn't pass cleanly
        if not primary_clean and len(all_urls) > 1:
            rest_urls = all_urls[1:4]
            loaded_rest = await asyncio.gather(*(self._load_best_res(u) for u in rest_urls), return_exceptions=True)
            for u, res in zip(rest_urls, loaded_rest, strict=True):
                if isinstance(res, BaseException):
                    if first_err is None and isinstance(res, Exception):
                        first_err = res
                    continue
                valid_sources.append((u, res))
                cut = await asyncio.to_thread(cut_out_product, res, self.bg_remover, slot=slot)
                if cut is not None:
                    q = await asyncio.to_thread(inspect_cutout_quality, cut, slot, title=title)
                    cv_candidates.append((cut, q, res))
                else:
                    cv_candidates.append((res, CutoutQuality(False, False, 0.0, 0, reason="no_mask"), res))

        if not valid_sources:
            if first_err is not None:
                raise first_err
            return CutoutOutcome(image_url=None, quality="load_failed")

        best_valid_cv: tuple[Image.Image, CutoutQuality] | None = None
        for cut, q, _ in cv_candidates:
            if q.is_valid and q.is_single_garment:
                if best_valid_cv is None or q.confidence > best_valid_cv[1].confidence:
                    best_valid_cv = (cut, q)

        best_cut: Image.Image | None = best_valid_cv[0] if (best_valid_cv and not multipack_hint) else None
        best_q: CutoutQuality | None = best_valid_cv[1] if (best_valid_cv and not multipack_hint) else None
        quality_tag = "cv_clean"

        # Invoke Google AI Studio Gemini Vision when CV couldn't find a clean solo garment (unless fast_only)
        needs_gemini_audit = (not fast_only) and (
            best_cut is None
            or multipack_hint
            or (best_q is not None and best_q.confidence < 0.78 and len(valid_sources) > 1)
        )
        if needs_gemini_audit:
            audit = await self._audit_candidates_with_gemini(
                [img for _, img in valid_sources],
                slot=slot,
                title=title,
            )
            if audit is not None:
                if (
                    0 <= audit.best_index < len(cv_candidates)
                    and not audit.is_multipack_or_stack
                    and not audit.has_human_model
                    and not audit.is_folded_or_packaged
                ):
                    cand_cut, cand_q, _ = cv_candidates[audit.best_index]
                    if cand_q.reason not in {"no_mask", "rectangular_background"}:
                        best_cut = cand_cut
                        pair_flag = (audit.shoe_count == 1) if slot in {"shoes", "footwear"} else cand_q.render_as_pair
                        best_q = CutoutQuality(
                            True,
                            True,
                            cand_q.symmetry_iou,
                            cand_q.component_count,
                            render_as_pair=pair_flag,
                            confidence=0.92,
                        )
                        quality_tag = "gemini_selected_gallery"
                else:
                    best_cut = None
                    isolated = await self._isolate_single_garment_with_gemini(
                        valid_sources[0][1],
                        slot=slot,
                        description=audit.primary_garment_description or (title or ""),
                    )
                    if isolated is not None:
                        iso_q = await asyncio.to_thread(inspect_cutout_quality, isolated, slot, title=title)
                        if iso_q.reason != "rectangular_background":
                            best_cut = isolated
                            best_q = iso_q
                            quality_tag = "gemini_isolated_single"

        if best_cut is None and best_valid_cv is not None:
            best_cut, best_q = best_valid_cv
            quality_tag = "cv_clean_gallery"

        if best_cut is None:
            outcome = CutoutOutcome(image_url=None, quality="rejected_unclean")
            self._mem_cache[digest] = outcome
            if product_id and not fast_only:
                asyncio.create_task(self._persist_product_cutout(product_id, None, None, studio_ready=False))
            return outcome

        png_bytes = await asyncio.to_thread(to_png_bytes, best_cut)
        saved_url = await self.storage.put(path, png_bytes)
        render_pair = best_q.render_as_pair if best_q is not None else None
        outcome = CutoutOutcome(image_url=saved_url, render_as_pair=render_pair, quality=quality_tag)

        self._mem_cache[digest] = outcome
        if len(self._mem_cache) > 512:
            self._mem_cache.popitem(last=False)

        if product_id and saved_url:
            asyncio.create_task(self._persist_product_cutout(product_id, saved_url, render_pair, studio_ready=True))

        return outcome

    async def run_batch(
        self,
        requests: list[dict[str, Any]],
        *,
        fast_only: bool = False,
    ) -> list[CutoutOutcome]:
        """Process up to 8 product cutouts concurrently with bounded latency."""
        sem = asyncio.Semaphore(4)

        async def _one(item: dict[str, Any]) -> CutoutOutcome:
            async with sem:
                try:
                    return await asyncio.wait_for(
                        self.run_smart(
                            str(item["image_url"]),
                            candidate_urls=[str(u) for u in (item.get("candidate_urls") or [])],
                            slot=item.get("slot"),
                            title=item.get("title"),
                            product_id=item.get("product_id"),
                            fast_only=fast_only,
                        ),
                        timeout=6.0 if fast_only else 12.0,
                    )
                except Exception as exc:
                    log.debug("Batch cutout item failed: %s", exc)
                    return CutoutOutcome(image_url=None, quality="load_failed")

        return list(await asyncio.gather(*(_one(r) for r in requests[:8])))
