"""Extract a marketplace garment as a clean solo RGBA asset for Style Studio Shuffle.

Handles real-world Vietnamese e-commerce & local-brand catalog challenges at scale:
1. White-garment-safe border flood-fill + edge gradient stop (never eats white/cream shirts).
2. Symmetry & connected-component quality gate that catches 3-4 stacked t-shirt fans, collages,
   and multi-item grids across `candidate_urls` and automatically selects a solo variant photo.
3. Shoe single-vs-pair detection (`render_as_pair`) so 2-shoe photos aren't mirrored into 4 shoes.
4. Google AI Studio Gemini Vision (`gemini-2.5-flash`) + Gemini Image Isolation (`gemini_image_model`)
   for listings where every image has a human model, folded garment, or multi-color stack.
5. Persistent write-back of `cutout_url` + `render_as_pair` + `studio_ready` to `CatalogRepository`.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageFilter, ImageOps
from pydantic import BaseModel, Field

from .ports import BackgroundRemover, Storage
from .providers.loader import HttpImageLoader, pixels, to_jpeg_bytes, to_png_bytes

log = logging.getLogger("outfit.cutout")

_PLACEHOLDER_HOSTS = ("placehold.co", "via.placeholder.com", "dummyimage.com")
_CLOTHING_SYMMETRIC_SLOTS = frozenset({"tops", "outerwear", "bottoms", "dresses", "top", "outer", "bottom"})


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
            "with NO human model and NO multi-shirt stack. Set -1 if none of the images qualify."
        ),
    )
    has_human_model: bool = Field(
        default=False,
        description="True if the best candidate image shows a person/body parts wearing the item.",
    )
    is_multipack_or_stack: bool = Field(
        default=False,
        description="True if the image shows 2+ garments stacked/fanned out (e.g. 4 t-shirts in different colors).",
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
- MUST show strictly ONE single garment (for shoes: 1 shoe or 1 pair of 2 shoes).
- REJECT cover photos with 2, 3, or 4 stacked/overlapping shirts in multiple colors (`is_multipack_or_stack=true`).
- REJECT photos worn by a human model showing head, arms, hands, or legs (`has_human_model=true`).
- REJECT folded garments in boxes/plastic (`is_folded_or_packaged=true`).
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
    # Only strip if row `top_scan` transitions into a DIFFERENT uniform backdrop (letterbox/border frame);
    # otherwise it's the photo's own studio margin — keep at least 6px margin intact!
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


def _foreground_mask(image: Image.Image) -> Image.Image | None:
    sample = image.convert("RGB")
    sample.thumbnail((448, 448))
    width, height = sample.size
    size = width * height
    # Non-white garment on a bright white marketplace card with corner badges/frames.
    foreground = bytearray(int(min(rgb) < 220 or max(rgb) - min(rgb) > 32) for rgb in pixels(sample))
    if foreground.count(0) < size * 0.28:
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
            best, best_score, best_dims = region, score, (span_x, span_y)

    if not best:
        return None
    # Guard against white shirts where only a small dark collar tag / chest print passed `min(rgb) < 220`:
    # let `_border_flood_mask` extract the full white garment instead of cropping just the logo.
    if best_dims[0] < width * 0.26 and best_dims[1] < height * 0.26:
        return None

    mask = bytearray(size)
    for index in best:
        mask[index] = 255
    return Image.frombytes("L", sample.size, bytes(mask)).resize(image.size, Image.Resampling.BILINEAR)


def _border_flood_mask(image: Image.Image) -> Image.Image | None:
    """
    White-garment-safe background flood-fill:
    Combines border median color tolerance with local neighbor gradient checks so light/white
    garments (`#F5F5F3` cotton on `#FFFFFF` or `#EAE8E4` studio backdrop) retain crisp sleeves/torsos.
    """
    sample = image.convert("RGB")
    sample.thumbnail((384, 384))
    w, h = sample.size
    size = w * h
    rgb_list = list(pixels(sample))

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

    is_pure_white_bg = bg_r >= 248 and bg_g >= 248 and bg_b >= 248
    global_tol = 14 if is_pure_white_bg else (28 if min(bg_r, bg_g, bg_b) >= 232 else 42)
    step_tol = 9 if is_pure_white_bg else 18

    agree = sum(1 for r, g, b in border_colors if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) <= max(global_tol, 36))
    if agree < 5:
        return None

    visited = bytearray(size)
    bg_mask = bytearray(size)
    q: deque[int] = deque()

    def _matches_bg(idx: int, ref_idx: int | None = None) -> bool:
        r, g, b = rgb_list[idx]
        if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) > global_tol:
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
    if bg_count < size * 0.12 or fg_count < size * 0.06:
        return None

    # Keep only significant foreground components (drops stray corner badges/dust while keeping shoe pairs)
    fg = bytearray(0 if b else 1 for b in bg_mask)
    components: list[list[int]] = []
    for start in range(size):
        if not fg[start]:
            continue
        fg[start] = 0
        comp = [start]
        for cur in comp:
            cy, cx = divmod(cur, w)
            for nxt in (
                cur - 1 if cx > 0 else -1,
                cur + 1 if cx + 1 < w else -1,
                cur - w if cy > 0 else -1,
                cur + w if cy + 1 < h else -1,
            ):
                if nxt >= 0 and fg[nxt]:
                    fg[nxt] = 0
                    comp.append(nxt)
        components.append(comp)

    if not components:
        return None
    largest_area = max(len(c) for c in components)
    keep_mask = bytearray(size)
    for comp in components:
        if len(comp) >= max(int(size * 0.015), int(largest_area * 0.18)):
            for i in comp:
                keep_mask[i] = 255

    mask = Image.frombytes("L", sample.size, bytes(keep_mask)).filter(ImageFilter.GaussianBlur(radius=0.6))
    return mask.resize(image.size, Image.Resampling.BILINEAR)


def inspect_cutout_quality(cutout: Image.Image, slot: str | None = None) -> CutoutQuality:
    """
    Inspect an RGBA cutout for Style Studio paper-doll suitability:
    - Detects diagonal multi-shirt fan stacks (low horizontal mirror IoU, stair-step silhouette)
    - Detects multi-item grids (2+ disconnected components on non-shoe slots)
    - Determines `render_as_pair` (`True` = 1 solo shoe to mirror; `False` = already 2 shoes)
    """
    sample = cutout.convert("RGBA")
    sample.thumbnail((192, 192))
    w, h = sample.size
    if w < 24 or h < 24:
        return CutoutQuality(False, False, 0.0, 0, reason="too_small")

    alpha = sample.getchannel("A")
    bin_bytes = bytearray(1 if px >= 96 else 0 for px in pixels(alpha))
    total_fg = sum(bin_bytes)
    if total_fg < w * h * 0.08:
        return CutoutQuality(False, False, 0.0, 0, reason="empty_alpha")

    # Mirror symmetry IoU (single upright tops/bottoms/outerwear/dresses have high horizontal symmetry;
    # diagonal 3-4 t-shirt stacks like white->beige->olive->black have very low mirror IoU < 0.48!)
    mirrored = ImageOps.mirror(alpha)
    mir_bytes = bytearray(1 if px >= 96 else 0 for px in pixels(mirrored))
    inter = sum(1 for a, b in zip(bin_bytes, mir_bytes, strict=True) if a and b)
    union = sum(1 for a, b in zip(bin_bytes, mir_bytes, strict=True) if a or b)
    sym_iou = inter / max(1, union)

    # Connected components in alpha
    work = bytearray(bin_bytes)
    comp_sizes: list[int] = []
    for start in range(w * h):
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
        # 2 separated shoes OR 1 very wide pair silhouette -> already a pair, do NOT mirror into 4 shoes!
        aspect = cutout.width / max(1, cutout.height)
        is_pair_photo = num_major >= 2 or (aspect >= 1.85 and sym_iou >= 0.55)
        if num_major > 3:
            return CutoutQuality(False, False, sym_iou, num_major, render_as_pair=False, reason="multi_shoe_grid")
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
        # Diagonal 3-4 shirt fan stacks have staircase corners and mirror IoU typically 0.25..0.46
        if sym_iou < 0.48:
            return CutoutQuality(False, False, sym_iou, num_major, reason="asymmetric_multipack_or_pose")
        conf = min(0.95, 0.45 + 0.5 * sym_iou)
        return CutoutQuality(True, True, round(sym_iou, 3), num_major, confidence=round(conf, 3))

    return CutoutQuality(
        is_valid=num_major <= 2,
        is_single_garment=num_major <= 1,
        symmetry_iou=round(sym_iou, 3),
        component_count=num_major,
        confidence=0.8 if num_major <= 1 else 0.5,
    )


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
    def __init__(
        self,
        loader: HttpImageLoader,
        storage: Storage,
        bg_remover: BackgroundRemover,
        *,
        llm: Any = None,
        settings: Any = None,
        repo: Any = None,
    ):
        self.loader = loader
        self.storage = storage
        self.bg_remover = bg_remover
        self.llm = llm
        self.settings = settings
        self.repo = repo
        self._genai_client: Any = None
        self._mem_cache: OrderedDict[str, CutoutOutcome] = OrderedDict()

    def _gemini_image_ready(self) -> bool:
        if self.settings is None:
            return False
        if getattr(self.settings, "disable_gemini_api", False):
            return False
        return bool(getattr(self.settings, "gemini_api_key", ""))

    def _get_genai_client(self) -> Any:
        if self._genai_client is None:
            from google import genai

            self._genai_client = genai.Client(api_key=self.settings.gemini_api_key)
        return self._genai_client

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
            t.thumbnail((512, 512))
            thumbs.append(to_jpeg_bytes(t))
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
                timeout=6.0,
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
        to extract ONE single unfolded, upright, front-facing garment onto pure `#FFFFFF` background
        when the store only provides a 4-shirt stack, folded pack, or model lookbook photo.
        """
        if not self._gemini_image_ready():
            return None
        model_name = getattr(self.settings, "gemini_image_model", "") or "gemini-2.5-flash-image"
        slot_label = (slot or "garment").replace("_", " ")
        desc_clause = f" ({description})" if description else ""
        prompt = (
            f"Extract ONLY ONE single {slot_label}{desc_clause} from this product photo as a clean, flat, "
            "unfolded, upright, front-facing e-commerce packshot centered on a pure solid #FFFFFF white background. "
            "If multiple color variants or stacked shirts are shown, extract ONLY the single front-most garment. "
            "Remove all duplicate garments, human body parts (head, neck, arms, hands, legs), hangers, shadows, "
            "text, and frames. Preserve the exact color, fabric texture, collar, and logo of that single item."
        )
        try:
            from google.genai import types

            src_rgb = source_image.convert("RGB")
            src_rgb.thumbnail((768, 768))
            part = types.Part.from_bytes(data=to_jpeg_bytes(src_rgb), mime_type="image/jpeg")
            resp = await asyncio.wait_for(
                self._get_genai_client().aio.models.generate_content(
                    model=model_name,
                    contents=[prompt, part],
                    config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
                ),
                timeout=12.0,
            )
            for cand in resp.candidates or []:
                for p in (cand.content.parts if cand.content else []) or []:
                    if p.inline_data and p.inline_data.data:
                        isolated = Image.open(io.BytesIO(p.inline_data.data)).convert("RGBA")
                        return cut_out_product(isolated, self.bg_remover)
        except Exception as exc:
            log.debug("Gemini single-garment isolation skipped (%s): %s", model_name, exc)
        return None

    async def _persist_product_cutout(
        self,
        product_id: str | None,
        cutout_url: str | None,
        render_as_pair: bool | None,
    ) -> None:
        if not product_id or not cutout_url or self.repo is None:
            return
        try:
            patch: dict[str, Any] = {"cutout_url": cutout_url, "studio_ready": True}
            if render_as_pair is not None:
                patch["render_as_pair"] = render_as_pair
            await self.repo.update_product_fields(product_id, attributes_patch=patch)
        except Exception as exc:
            log.debug("Could not persist cutout_url for %s: %s", product_id, exc)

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

        # Prioritize clean packshot URL over `images[0]` cover when multi-pack or noisy URL tokens exist
        preferred = select_clean_gallery_url(all_urls, title or "")
        if preferred and preferred in all_urls and all_urls[0] != preferred:
            all_urls.remove(preferred)
            all_urls.insert(0, preferred)

        cache_sig = "|".join([all_urls[0], *(all_urls[1:4]), slot or "", self.bg_remover.name])
        digest = hashlib.sha256(cache_sig.encode("utf-8")).hexdigest()[:32]
        if digest in self._mem_cache:
            self._mem_cache.move_to_end(digest)
            return self._mem_cache[digest]

        path = f"product-cutouts/v3-{self.bg_remover.name}-{digest}.png"
        if await self.storage.exists(path) and slot not in {"shoes", "footwear"}:
            cached_url = self.storage.public_url(path)
            out = CutoutOutcome(image_url=cached_url, quality="cached")
            self._mem_cache[digest] = out
            return out

        # Fetch up to 4 candidate gallery shots in parallel
        target_urls = all_urls[:4]
        loaded_results = await asyncio.gather(
            *(self.loader.load_public(u) for u in target_urls),
            return_exceptions=True,
        )
        valid_sources: list[tuple[str, Image.Image]] = []
        first_err: Exception | None = None
        for u, res in zip(target_urls, loaded_results, strict=True):
            if isinstance(res, BaseException):
                if first_err is None and isinstance(res, Exception):
                    first_err = res
                continue
            valid_sources.append((u, res))

        if not valid_sources:
            if first_err is not None:
                raise first_err
            return CutoutOutcome(image_url=None, quality="load_failed")

        # Evaluate local white-safe CV cutout + symmetry/component quality across gallery candidates
        cv_candidates: list[tuple[Image.Image, CutoutQuality, Image.Image]] = []
        for _, raw_img in valid_sources:
            cut = await asyncio.to_thread(cut_out_product, raw_img, self.bg_remover)
            if cut is not None:
                q = await asyncio.to_thread(inspect_cutout_quality, cut, slot)
                cv_candidates.append((cut, q, raw_img))
            else:
                cv_candidates.append((raw_img, CutoutQuality(False, False, 0.0, 0, reason="no_mask"), raw_img))

        multipack_hint = is_multipack_title(title or "")
        best_valid_cv: tuple[Image.Image, CutoutQuality] | None = None
        for cut, q, _ in cv_candidates:
            if q.is_valid and q.is_single_garment:
                if best_valid_cv is None or q.confidence > best_valid_cv[1].confidence:
                    best_valid_cv = (cut, q)

        best_cut: Image.Image | None = best_valid_cv[0] if (best_valid_cv and not multipack_hint) else None
        best_q: CutoutQuality | None = best_valid_cv[1] if (best_valid_cv and not multipack_hint) else None
        quality_tag = "cv_clean"

        # Invoke Google AI Studio Gemini Vision when CV couldn't find a clean solo garment,
        # when title hints at a multipack/combo, or when multiple gallery images need disambiguation.
        needs_gemini_audit = (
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
                    if cand_q.reason != "no_mask":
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
                    # All store images have stacked shirts, human model, or folded clothes -> isolate 1 garment via Gemini Image!
                    best_cut = None
                    isolated = await self._isolate_single_garment_with_gemini(
                        valid_sources[0][1],
                        slot=slot,
                        description=audit.primary_garment_description or (title or ""),
                    )
                    if isolated is not None:
                        iso_q = await asyncio.to_thread(inspect_cutout_quality, isolated, slot)
                        best_cut = isolated
                        best_q = iso_q
                        quality_tag = "gemini_isolated_single"

        # Deterministic fallback when Gemini API is disabled or skipped:
        # prefer a candidate that passed `inspect_cutout_quality`, and never pass an asymmetric stack for clothing slots.
        if best_cut is None and best_valid_cv is not None:
            best_cut, best_q = best_valid_cv
            quality_tag = "cv_clean_gallery"
        if best_cut is None and not slot and (self.llm is None or getattr(self.llm, "name", "") == "local-heuristic"):
            for cut, q, _ in cv_candidates:
                if q.reason != "no_mask" and q.component_count <= 2:
                    best_cut, best_q = cut, q
                    quality_tag = "cv_fallback"
                    break

        if best_cut is None:
            return CutoutOutcome(image_url=None, quality="rejected_unclean")

        png_bytes = await asyncio.to_thread(to_png_bytes, best_cut)
        saved_url = await self.storage.put(path, png_bytes)
        render_pair = best_q.render_as_pair if best_q is not None else None
        outcome = CutoutOutcome(image_url=saved_url, render_as_pair=render_pair, quality=quality_tag)

        self._mem_cache[digest] = outcome
        if len(self._mem_cache) > 512:
            self._mem_cache.popitem(last=False)

        if product_id and saved_url:
            asyncio.create_task(self._persist_product_cutout(product_id, saved_url, render_pair))

        return outcome
