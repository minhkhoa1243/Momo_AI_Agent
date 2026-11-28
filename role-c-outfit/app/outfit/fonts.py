"""Font cho chữ tiếng Việt trên ảnh (flat-lay). Font mặc định của Pillow không có dấu tiếng Việt,
nên thử các font hệ thống phổ biến; không có font nào thì bỏ dấu để không bị lỗi encode.

Trên Railway (Docker python:3.12-slim) nên cài font: apt-get install -y fonts-dejavu-core
hoặc đặt file .ttf vào app/outfit/fixtures/fonts/ rồi trỏ OUTFIT_FONT tới đó.
"""

from __future__ import annotations

import os
import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

CANDIDATES = [
    os.environ.get("OUTFIT_FONT", ""),
    str(Path(__file__).parent / "fixtures" / "fonts" / "font.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


@lru_cache
def get_font(size: int = 22) -> tuple[ImageFont.ImageFont | ImageFont.FreeTypeFont, bool]:
    """Trả (font, hỗ_trợ_tiếng_việt)."""
    for p in CANDIDATES:
        if p and Path(p).is_file():
            try:
                return ImageFont.truetype(p, size), True
            except OSError:
                continue
    return ImageFont.load_default(), False


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def text_for(font_ok: bool, text: str) -> str:
    return text if font_ok else strip_accents(text)
