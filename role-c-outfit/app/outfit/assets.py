"""Ảnh cho chế độ local: hình nhân và ảnh sản phẩm vẽ bằng Pillow (nền trong suốt).

Mục đích: chạy trọn luồng decompose → compose → flat-lay → render mà KHÔNG cần mạng hay key.
Ở cloud, hình nhân thật được sinh bằng jobs/generate_mannequins.py với MANNEQUIN_PROMPT.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from .colors import rgb_of
from .mannequin import HEIGHT_REPR, all_specs, mannequin_id
from .providers.loader import to_png_bytes

MANNEQUIN_SIZE = (640, 960)
MANNEQUIN_BG = (236, 233, 228)
MANNEQUIN_BODY = (196, 190, 184)

MANNEQUIN_PROMPT = (
    "Full-body studio photo of a faceless, featureless fashion mannequin, {gender} body, "
    "about {height} cm tall, {shape} build, standing straight facing the camera, arms slightly away "
    "from the body, wearing only plain light-gray underwear, smooth matte light-beige surface, "
    "plain light warm-gray background, soft even lighting, centered, entire body from head to feet "
    "visible, 2:3 portrait. No face, no hair, no text."
)
SHAPE_WORDS = {
    "slim": "slim",
    "regular": "average",
    "broad": "sturdy, broad-shouldered",
    "plus": "plus-size, full-figured",
}

_WIDTH = {"slim": 0.80, "regular": 0.92, "broad": 1.05, "plus": 1.20}
_HEIGHT_FRAC = {"short": 0.80, "medium": 0.87, "tall": 0.94}


def draw_mannequin(gender: str, band: str, shape: str) -> Image.Image:
    W, H = MANNEQUIN_SIZE
    img = Image.new("RGB", (W, H), MANNEQUIN_BG)
    d = ImageDraw.Draw(img)
    fh = H * _HEIGHT_FRAC[band]
    top = (H - fh) / 2 + 10
    cx = W / 2
    k = _WIDTH[shape]
    sh = (0.17 if gender == "male" else 0.14) * fh * k / 2 * 1.9  # nửa bề rộng vai
    hip = (0.13 if gender == "male" else 0.16) * fh * k / 2 * 1.9
    head_r = fh * 0.062
    d.ellipse((cx - head_r * 0.85, top, cx + head_r * 0.85, top + head_r * 2), fill=MANNEQUIN_BODY)
    neck_y = top + head_r * 2
    d.rectangle((cx - head_r * 0.35, neck_y - 2, cx + head_r * 0.35, neck_y + fh * 0.03), fill=MANNEQUIN_BODY)
    sy = neck_y + fh * 0.03
    waist_y, hip_y = top + fh * 0.40, top + fh * 0.50
    d.polygon(
        [
            (cx - sh, sy),
            (cx + sh, sy),
            (cx + hip * 0.85, waist_y),
            (cx + hip, hip_y),
            (cx - hip, hip_y),
            (cx - hip * 0.85, waist_y),
        ],
        fill=MANNEQUIN_BODY,
    )
    arm_w = fh * 0.035 * k
    for s in (-1, 1):
        d.polygon(
            [
                (cx + s * sh, sy),
                (cx + s * (sh + arm_w), sy + 4),
                (cx + s * (sh + arm_w * 2.2), top + fh * 0.50),
                (cx + s * (sh + arm_w * 1.0), top + fh * 0.50),
            ],
            fill=MANNEQUIN_BODY,
        )
    leg_w = hip * 0.82
    foot_y = top + fh
    for s in (-1, 1):
        d.polygon(
            [
                (cx + s * 4, hip_y - 4),
                (cx + s * hip, hip_y - 4),
                (cx + s * (leg_w * 0.6), foot_y - fh * 0.03),
                (cx + s * 8, foot_y - fh * 0.03),
            ],
            fill=MANNEQUIN_BODY,
        )
        d.ellipse(
            (
                cx + s * 8 - (leg_w * 0.5 if s < 0 else 0),
                foot_y - fh * 0.04,
                cx + s * 8 + (leg_w * 0.5 if s > 0 else 0),
                foot_y,
            ),
            fill=MANNEQUIN_BODY,
        )
    return img


def _garment_polygon(category: str, w: int, h: int) -> list[tuple[float, float]] | None:
    if category in ("tops", "outerwear"):
        sleeve = 0.30 if category == "tops" else 0.42
        return [
            (0.32 * w, 0.12 * h),
            (0.68 * w, 0.12 * h),
            (0.95 * w, sleeve * h),
            (0.85 * w, (sleeve + 0.12) * h),
            (0.76 * w, 0.36 * h),
            (0.76 * w, 0.90 * h),
            (0.24 * w, 0.90 * h),
            (0.24 * w, 0.36 * h),
            (0.15 * w, (sleeve + 0.12) * h),
            (0.05 * w, sleeve * h),
        ]
    if category == "bottoms":
        return [
            (0.25 * w, 0.06 * h),
            (0.75 * w, 0.06 * h),
            (0.80 * w, 0.95 * h),
            (0.56 * w, 0.95 * h),
            (0.50 * w, 0.30 * h),
            (0.44 * w, 0.95 * h),
            (0.20 * w, 0.95 * h),
        ]
    if category == "dresses":
        return [
            (0.36 * w, 0.06 * h),
            (0.64 * w, 0.06 * h),
            (0.70 * w, 0.38 * h),
            (0.88 * w, 0.95 * h),
            (0.12 * w, 0.95 * h),
            (0.30 * w, 0.38 * h),
        ]
    return None


def draw_product(category: str, color: str | None) -> Image.Image:
    """Ảnh sản phẩm giả, nền trong suốt (giống ảnh đã tách nền ở C5)."""
    w, h = 600, 600
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fill = (*rgb_of(color), 255)
    outline = (60, 60, 60, 255)
    poly = _garment_polygon(category, w, h)
    if poly:
        d.polygon(poly, fill=fill, outline=outline)
        if category == "outerwear":
            d.line((0.5 * w, 0.14 * h, 0.5 * w, 0.9 * h), fill=outline, width=4)  # khóa kéo
    elif category == "shoes":
        for x0 in (0.06, 0.52):
            d.rounded_rectangle((x0 * w, 0.40 * h, (x0 + 0.42) * w, 0.62 * h), radius=40, fill=fill, outline=outline)
            d.rectangle((x0 * w, 0.58 * h, (x0 + 0.42) * w, 0.64 * h), fill=(235, 235, 235, 255), outline=outline)
    elif category == "bags":
        d.arc((0.30 * w, 0.10 * h, 0.70 * w, 0.50 * h), 180, 360, fill=outline, width=10)
        d.rounded_rectangle((0.18 * w, 0.30 * h, 0.82 * w, 0.85 * h), radius=24, fill=fill, outline=outline)
    else:  # accessories: mũ
        d.pieslice((0.20 * w, 0.25 * h, 0.80 * w, 0.85 * h), 180, 360, fill=fill, outline=outline)
        d.ellipse((0.10 * w, 0.50 * h, 0.90 * w, 0.62 * h), fill=fill, outline=outline)
    return img


async def ensure_local_assets(storage, products) -> dict[str, int]:
    """Tạo ảnh hình nhân + ảnh sản phẩm nếu chưa có. Idempotent — gọi bao nhiêu lần cũng được."""
    made = {"mannequins": 0, "products": 0}
    for g, b, s in all_specs():
        path = f"mannequins/{mannequin_id(g, b, s)}.png"
        if not await storage.exists(path):
            await storage.put(path, to_png_bytes(draw_mannequin(g, b, s)))
            made["mannequins"] += 1
    for p in products:
        path = f"products/{p.id}.png"
        if not await storage.exists(path):
            await storage.put(path, to_png_bytes(draw_product(p.category, p.attributes.get("color"))))
            made["products"] += 1
    return made


def mannequin_prompt(gender: str, band: str, shape: str) -> str:
    return MANNEQUIN_PROMPT.format(gender=gender, height=HEIGHT_REPR[gender][band], shape=SHAPE_WORDS[shape])
