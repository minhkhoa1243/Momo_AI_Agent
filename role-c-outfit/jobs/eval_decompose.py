"""C4 — Nghiệm thu tách món: "JSON món + thuộc tính đúng trên 5 ảnh mẫu".

    uv run python -m jobs.eval_decompose                     # dùng VISION_PROVIDER trong .env
    VISION_PROVIDER=heuristic uv run python -m jobs.eval_decompose

Đọc eval/outfits/expected.json: {"ảnh.png": {"gender": ..., "items": [{"category", "color"}]}}
Một ảnh ĐẠT khi: tìm đủ mọi danh mục mong đợi (recall = 1) và ≥ 80% màu đúng trên các món tìm được.
Chạy lại sau mỗi lần đổi prompt / model vision để biết có tiến hay lùi.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from app.outfit.schemas import DecomposeRequest

from .common import boot, table

# Chạy từ thư mục gốc của service; đổi bằng OUTFIT_EVAL_DIR nếu đặt ảnh chỗ khác
EVAL_DIR = Path(os.environ.get("OUTFIT_EVAL_DIR", "eval/outfits"))
COLOR_PASS = 0.8


async def main() -> None:
    exp_file = EVAL_DIR / "expected.json"
    if not exp_file.exists():
        raise SystemExit("Chưa có eval/outfits/expected.json — chạy: uv run python -m jobs.make_sample_outfits")
    expected = json.loads(exp_file.read_text(encoding="utf-8"))
    c = await boot()
    rows, passed = [], 0
    for fname, exp in expected.items():
        res = await c.decompose.run(DecomposeRequest(image_url=str(EVAL_DIR / fname), gender=exp.get("gender")))
        got = {i.category: i for i in res.items}
        exp_items = {e["category"]: e for e in exp["items"]}
        found = [k for k in exp_items if k in got]
        color_ok = [k for k in found if got[k].color == exp_items[k].get("color")]
        recall = len(found) / len(exp_items) if exp_items else 1
        precision = len(found) / len(got) if got else 0
        color_acc = len(color_ok) / len(found) if found else 0
        ok = recall == 1 and color_acc >= COLOR_PASS
        passed += ok
        rows.append(
            {
                "ảnh": fname,
                "đạt": "✓" if ok else "✗",
                "recall": f"{recall:.2f}",
                "precision": f"{precision:.2f}",
                "màu đúng": f"{color_acc:.2f}",
                "sai": "; ".join(
                    [f"{k}: {got[k].color}≠{exp_items[k]['color']}" for k in found if k not in color_ok]
                    + [f"thiếu {k}" for k in exp_items if k not in got]
                ),
                "provider": res.provider,
                "ms": res.latency_ms,
            }
        )
    print(table(rows, ["ảnh", "đạt", "recall", "precision", "màu đúng", "sai", "provider", "ms"]))
    print(f"\nKết quả: {passed}/{len(expected)} ảnh đạt (tiêu chí C4: 5/5)")


if __name__ == "__main__":
    asyncio.run(main())
