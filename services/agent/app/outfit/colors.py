"""Bảng màu chuẩn dùng chung cho tách món (C4), luật phối (C6) và ảnh placeholder.

Màu luôn được lưu bằng KHÓA tiếng Anh (black, olive…). UI dịch sang tiếng Việt bằng COLOR_VI.
Thêm màu mới: thêm 1 dòng vào COLORS (rgb, neutral) và 1 dòng vào COLOR_VI.
"""

from __future__ import annotations

import colorsys

# key: ((r, g, b), là màu trung tính?)
COLORS: dict[str, tuple[tuple[int, int, int], bool]] = {
    "black": ((25, 25, 28), True),
    "white": ((242, 242, 238), True),
    "gray": ((135, 135, 135), True),
    "beige": ((215, 195, 160), True),
    "cream": ((240, 230, 205), True),
    "navy": ((30, 40, 85), True),
    "denim": ((75, 105, 145), True),
    "brown": ((115, 75, 45), True),
    "olive": ((105, 110, 55), False),
    "green": ((45, 140, 75), False),
    "blue": ((40, 95, 200), False),
    "red": ((195, 35, 45), False),
    "pink": ((235, 150, 180), False),
    "yellow": ((235, 205, 55), False),
    "orange": ((235, 125, 40), False),
    "purple": ((120, 65, 160), False),
}

COLOR_VI: dict[str, str] = {
    "black": "đen",
    "white": "trắng",
    "gray": "xám",
    "beige": "be",
    "cream": "kem",
    "navy": "xanh navy",
    "denim": "xanh denim",
    "brown": "nâu",
    "olive": "xanh rêu",
    "green": "xanh lá",
    "blue": "xanh dương",
    "red": "đỏ",
    "pink": "hồng",
    "yellow": "vàng",
    "orange": "cam",
    "purple": "tím",
}


def rgb_of(color: str | None) -> tuple[int, int, int]:
    return COLORS.get(color or "", ((160, 160, 160), True))[0]


def is_neutral(color: str | None) -> bool:
    return COLORS.get(color or "", ((0, 0, 0), True))[1]


def hue_deg(color: str) -> float:
    r, g, b = (c / 255 for c in rgb_of(color))
    h, _, _ = colorsys.rgb_to_hls(r, g, b)
    return h * 360


def hex_of(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def nearest_color(rgb: tuple[float, float, float]) -> str:
    """Ánh xạ RGB bất kỳ về khóa màu gần nhất (khoảng cách có trọng số theo cảm nhận)."""
    r, g, b = rgb

    def dist(c: tuple[int, int, int]) -> float:
        rm = (r + c[0]) / 2
        return (2 + rm / 256) * (r - c[0]) ** 2 + 4 * (g - c[1]) ** 2 + (2 + (255 - rm) / 256) * (b - c[2]) ** 2

    return min(COLORS, key=lambda k: dist(COLORS[k][0]))
