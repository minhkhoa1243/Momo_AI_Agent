"""Tạo 5 ảnh outfit TỔNG HỢP (hình nhân + ảnh sản phẩm giả) vào eval/outfits/ kèm expected.json.

    uv run python -m jobs.make_sample_outfits

Chỉ để chạy thử pipeline eval khi chưa có ảnh thật. Việc G3 của đội là thay bằng 5 ảnh outfit THẬT
(ảnh đứng, thấy toàn thân) và sửa expected.json cho đúng món + màu trong từng ảnh.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
from pathlib import Path

from PIL import Image

from app.outfit.assets import draw_mannequin, draw_product
from app.outfit.providers.render import LocalCompositeRender

# Chạy từ thư mục gốc của service; đổi bằng OUTFIT_EVAL_DIR nếu đặt ảnh chỗ khác
OUT = Path(os.environ.get("OUTFIT_EVAL_DIR", "eval/outfits"))

SAMPLES = [
    ("sample_01", "male", [("tops", "white"), ("bottoms", "denim"), ("shoes", "black")]),
    ("sample_02", "male", [("tops", "black"), ("bottoms", "beige"), ("shoes", "white")]),
    ("sample_03", "female", [("tops", "pink"), ("bottoms", "denim"), ("shoes", "white")]),
    ("sample_04", "female", [("tops", "white"), ("bottoms", "black"), ("shoes", "black")]),
    ("sample_05", "male", [("tops", "red"), ("bottoms", "navy"), ("shoes", "brown")]),
]


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240 (script CLI, chặn I/O không sao)
    expected = {}
    r = LocalCompositeRender()
    for name, gender, items in SAMPLES:
        m = draw_mannequin(gender, "medium", "regular")
        png = await r.render(m, [(cat, draw_product(cat, color)) for cat, color in items])
        Image.open(io.BytesIO(png)).save(OUT / f"{name}.png")
        expected[f"{name}.png"] = {"gender": gender, "items": [{"category": c, "color": k} for c, k in items]}
    (OUT / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1))
    print(f"Đã tạo {len(SAMPLES)} ảnh + expected.json trong {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
