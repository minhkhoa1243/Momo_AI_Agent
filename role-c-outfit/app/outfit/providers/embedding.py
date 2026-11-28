"""C5 — Embedding ảnh sản phẩm (giao cho B: gom sản phẩm B10, tìm bằng ảnh P1) + tách nền.

Cả hai embedder đều trả vector 512 chiều, L2-normalize → cosine = tích vô hướng.
QUAN TRỌNG: không trộn vector của 2 embedder khác nhau trong cùng cột products.image_embedding.
Đổi IMAGE_EMBEDDER thì phải chạy lại job embed_images với --force cho toàn bộ kho.
"""

from __future__ import annotations

import math

from PIL import Image

from ..config import OutfitSettings
from .loader import pixels


def cosine(a: list[float], b: list[float]) -> float:
    """B dùng hàm này trong price_compare.py: cộng điểm ảnh vào điều kiện gom."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class ColorHistogramEmbedder:
    """Histogram màu 8×8×8 = 512 chiều, bỏ pixel nền trắng/trong suốt. 0 phụ thuộc, chạy mọi nơi.
    Đủ tốt để nhận ra 2 ảnh của CÙNG một sản phẩm; không hiểu ngữ nghĩa (kiểu dáng)."""

    name = "color_hist"
    dim = 512

    def embed(self, image: Image.Image) -> list[float]:
        img = image.convert("RGBA").resize((96, 96))
        hist = [0.0] * 512
        for r, g, b, a in pixels(img):
            if a < 128 or (r > 235 and g > 235 and b > 235):
                continue
            hist[(r >> 5) * 64 + (g >> 5) * 8 + (b >> 5)] += 1
        n = math.sqrt(sum(h * h for h in hist)) or 1.0
        return [h / n for h in hist]


class ClipEmbedder:
    """open_clip ViT-B-32 (512 chiều). Chỉ dùng trong job (extra "ml"), không trong service luôn bật."""

    name = "clip"
    dim = 512

    def __init__(self) -> None:
        import open_clip
        import torch

        self.torch = torch
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            "ViT-B-32", pretrained="laion2b_s34b_b79k"
        )
        self.model.eval()

    def embed(self, image: Image.Image) -> list[float]:
        with self.torch.no_grad():
            x = self.preprocess(image.convert("RGB")).unsqueeze(0)
            v = self.model.encode_image(x)
            v = v / v.norm(dim=-1, keepdim=True)
        return v[0].tolist()


class NoBackgroundRemover:
    name = "none"

    def remove(self, image: Image.Image) -> Image.Image:
        return image.convert("RGBA")


class RembgRemover:
    name = "rembg"

    def __init__(self) -> None:
        from rembg import new_session, remove

        self._remove = remove
        self._session = new_session("u2net")

    def remove(self, image: Image.Image) -> Image.Image:
        return self._remove(image, session=self._session)


def build_embedder(s: OutfitSettings):
    return ClipEmbedder() if s.image_embedder == "clip" else ColorHistogramEmbedder()


def build_bg_remover(s: OutfitSettings):
    return RembgRemover() if s.bg_remover == "rembg" else NoBackgroundRemover()
