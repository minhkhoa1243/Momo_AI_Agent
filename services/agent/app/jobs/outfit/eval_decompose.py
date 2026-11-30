"""C4 — Nghiệm thu tách món: "JSON món + thuộc tính đúng trên 5 ảnh mẫu".

    uv run python -m app.jobs.outfit.eval_decompose                     # dùng VISION_PROVIDER trong .env
    VISION_PROVIDER=heuristic uv run python -m app.jobs.outfit.eval_decompose
    uv run python -m app.jobs.outfit.eval_decompose --acceptance --eval-dir /path/to/g3

Đọc eval/outfits/expected.json: {"ảnh.png": {"gender": ..., "items": [{"category", "color"}]}}
Một ảnh ĐẠT khi tìm đủ số món từng danh mục, không thừa món, và ≥ 80% màu đúng.
Chế độ nghiệm thu yêu cầu 5/5 ảnh qua Gemini, không tính kết quả fallback.
Chạy lại sau mỗi lần đổi prompt / model vision để biết có tiến hay lùi.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from app.outfit.config import get_settings
from app.outfit.decompose import DecomposeService
from app.outfit.providers.embedding import NoBackgroundRemover
from app.outfit.providers.loader import HttpImageLoader
from app.outfit.providers.storage import LocalStorage
from app.outfit.providers.vision import build_vision
from app.outfit.schemas import DecomposeRequest, GarmentItem

from .common import table


# Tự động tìm eval/outfits ở thư mục hiện tại (vd Docker /app/eval/outfits) hoặc thư mục gốc monorepo;
# đổi bằng OUTFIT_EVAL_DIR nếu cần.
def _default_eval_dir() -> Path:
    if "OUTFIT_EVAL_DIR" in os.environ:
        return Path(os.environ["OUTFIT_EVAL_DIR"])
    local = Path("eval/outfits")
    if local.exists():
        return local
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "eval" / "outfits"
        if candidate.exists():
            return candidate
    return local


EVAL_DIR = _default_eval_dir()
COLOR_PASS = 0.8
ACCEPTANCE_IMAGES = 5


def score_items(expected: list[dict[str, str]], actual: list[GarmentItem]) -> tuple[float, float, float, list[str]]:
    expected_categories = Counter(item["category"] for item in expected)
    actual_categories = Counter(item.category for item in actual)
    expected_colors = Counter((item["category"], item.get("color")) for item in expected)
    actual_colors = Counter((item.category, item.color) for item in actual)
    matched = (expected_categories & actual_categories).total()
    recall = matched / len(expected) if expected else 1.0
    precision = matched / len(actual) if actual else 0.0
    color_accuracy = (expected_colors & actual_colors).total() / matched if matched else 0.0
    errors = [
        f"thiếu {count} {category}/{color}" for (category, color), count in (expected_colors - actual_colors).items()
    ]
    errors += [f"thừa {count} {category}" for category, count in (actual_categories - expected_categories).items()]
    return recall, precision, color_accuracy, errors


async def main() -> None:
    ap = argparse.ArgumentParser(
        description="Evaluate outfit decomposition accuracy against eval/outfits/expected.json"
    )
    ap.add_argument("--eval-dir", type=Path, default=EVAL_DIR, help="Thư mục chứa ảnh mẫu và expected.json")
    ap.add_argument("--acceptance", action="store_true", help="Yêu cầu đạt 5/5 ảnh bằng Gemini (C4)")
    args = ap.parse_args()
    eval_dir = args.eval_dir

    exp_file = eval_dir / "expected.json"
    if not exp_file.exists():
        raise SystemExit(f"Chưa có {exp_file} — chạy: uv run python -m app.jobs.outfit.make_sample_outfits")
    expected = json.loads(exp_file.read_text(encoding="utf-8"))
    if not expected or any(not example["items"] for example in expected.values()):
        ap.error("expected.json cần bộ ảnh có ít nhất một món gắn nhãn trên mỗi ảnh")
    if args.acceptance and len(expected) != ACCEPTANCE_IMAGES:
        ap.error(f"Nghiệm thu C4 cần đúng {ACCEPTANCE_IMAGES} ảnh G3 đã gắn nhãn")
    settings = get_settings()
    vision = build_vision(settings)
    if args.acceptance and vision.name != "gemini":
        ap.error("Nghiệm thu C4 cần provider Gemini đã cấu hình")
    # Eval chỉ chấm danh mục và màu. Crop tạm thời không cần Supabase hay cache cloud.
    with TemporaryDirectory(prefix="momo-c4-") as output:
        storage = LocalStorage(Path(output), settings.public_base_url)
        loader = HttpImageLoader(storage, settings.image_fetch_timeout_s)
        decompose = DecomposeService(vision, loader, storage, NoBackgroundRemover(), settings)
        rows, passed = await evaluate_images(decompose, eval_dir, expected, acceptance=args.acceptance)
    print(table(rows, ["ảnh", "đạt", "recall", "precision", "màu đúng", "sai", "provider", "ms"]))
    print(f"\nKết quả: {passed}/{len(expected)} ảnh đạt (tiêu chí C4: 5/5)")
    if args.acceptance and passed != ACCEPTANCE_IMAGES:
        raise SystemExit(1)


async def evaluate_images(
    decompose: DecomposeService,
    eval_dir: Path,
    expected: dict,
    *,
    acceptance: bool,
) -> tuple[list[dict], int]:
    rows, passed = [], 0
    for fname, exp in expected.items():
        res = await decompose.run(DecomposeRequest(image_url=str(eval_dir / fname), gender=exp.get("gender")))
        recall, precision, color_acc, errors = score_items(exp["items"], res.items)
        expected_provider = not acceptance or res.provider == "gemini"
        if not expected_provider:
            errors.append(f"provider fallback: {res.provider}")
        ok = recall == precision == 1 and color_acc >= COLOR_PASS and expected_provider
        passed += ok
        rows.append(
            {
                "ảnh": fname,
                "đạt": "✓" if ok else "✗",
                "recall": f"{recall:.2f}",
                "precision": f"{precision:.2f}",
                "màu đúng": f"{color_acc:.2f}",
                "sai": "; ".join(errors),
                "provider": res.provider,
                "ms": res.latency_ms,
            }
        )
    return rows, passed


if __name__ == "__main__":
    asyncio.run(main())
