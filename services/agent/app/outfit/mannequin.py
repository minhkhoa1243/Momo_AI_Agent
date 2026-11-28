"""C2 + C3 — Thư viện hình nhân và hàm chọn hình nhân gần nhất.

24 hình nhân = 2 giới × 3 dải chiều cao × 4 vóc dáng (Overview §4.3).
Vóc dáng tính NỘI BỘ từ chiều cao/cân nặng; UI KHÔNG hiển thị BMI hay nhãn vóc dáng (Overview §4.2).
"""

from __future__ import annotations

from itertools import product
from typing import Literal

from .schemas import BodyProfile, Mannequin

HeightBand = Literal["short", "medium", "tall"]
BodyShape = Literal["slim", "regular", "broad", "plus"]

HEIGHT_BANDS: list[HeightBand] = ["short", "medium", "tall"]
BODY_SHAPES: list[BodyShape] = ["slim", "regular", "broad", "plus"]

# Ngưỡng chiều cao (cm): < a → short, < b → medium, còn lại tall
HEIGHT_CUTS = {"female": (155, 165), "male": (165, 175)}
# Chiều cao đại diện của từng dải (dùng khi vẽ / khi prompt sinh ảnh)
HEIGHT_REPR = {"female": {"short": 150, "medium": 160, "tall": 168}, "male": {"short": 160, "medium": 170, "tall": 180}}
# Ngưỡng BMI: < 18.5 slim, < 23 regular, < 27.5 broad, còn lại plus (ngưỡng châu Á)
BMI_CUTS = (18.5, 23.0, 27.5)
# Size → (chiều cao, cân nặng) trung bình khi người dùng chỉ chọn size
SIZE_DEFAULTS = {
    "female": {"S": (155, 45), "M": (160, 52), "L": (163, 60), "XL": (165, 70)},
    "male": {"S": (165, 55), "M": (170, 63), "L": (175, 73), "XL": (178, 85)},
}
DEFAULT_GENDER = "female"


def mannequin_id(gender: str, band: str, shape: str) -> str:
    return f"{gender}_{band}_{shape}"


def all_specs() -> list[tuple[str, HeightBand, BodyShape]]:
    return [(g, b, s) for g, b, s in product(("female", "male"), HEIGHT_BANDS, BODY_SHAPES)]


def build_catalog(public_url_for) -> list[Mannequin]:
    return [
        Mannequin(
            id=mannequin_id(g, b, s),
            gender=g,
            height_band=b,
            body_shape=s,  # type: ignore[arg-type]
            image_url=public_url_for(f"mannequins/{mannequin_id(g, b, s)}.png"),
        )
        for g, b, s in all_specs()
    ]


def height_band(gender: str, height_cm: float) -> HeightBand:
    a, b = HEIGHT_CUTS[gender]
    return "short" if height_cm < a else "medium" if height_cm < b else "tall"


def body_shape(height_cm: float, weight_kg: float) -> BodyShape:
    bmi = weight_kg / (height_cm / 100) ** 2
    for cut, shape in zip(BMI_CUTS, BODY_SHAPES, strict=False):
        if bmi < cut:
            return shape
    return "plus"


def match(profile: BodyProfile) -> tuple[str, HeightBand, BodyShape]:
    """Trả (gender, height_band, body_shape) của hình nhân gần nhất.

    Ưu tiên: chiều cao + cân nặng > size > mặc định (medium, regular).
    Chỉ có chiều cao → shape regular. Chỉ có cân nặng → dùng chiều cao đại diện medium.
    """
    gender = profile.gender if profile.gender in ("male", "female") else DEFAULT_GENDER
    h, w = profile.height_cm, profile.weight_kg
    if (h is None or w is None) and profile.size:
        dh, dw = SIZE_DEFAULTS[gender][profile.size]
        h, w = h or dh, w or dw
    if h is None and w is None:
        return gender, "medium", "regular"
    if h is None:
        h = HEIGHT_REPR[gender]["medium"]
    band = height_band(gender, h)
    shape = body_shape(h, w) if w is not None else "regular"
    return gender, band, shape
