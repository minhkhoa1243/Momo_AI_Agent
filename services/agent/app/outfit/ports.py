"""Các "cổng" (interface) của module Outfit.

Mỗi Protocol là một chỗ nối có thể thay implementation mà không sửa pipeline:
- Nhận từ B:   ProductSearch      (ứng viên sản phẩm — pipeline tìm kiếm §3)
- Giao cho B:  ImageEmbedder      (embedding ảnh cho gom sản phẩm B10 / tìm bằng ảnh)
- Cloud/local: VisionProvider, RenderProvider, Storage, JobStore, BackgroundRemover, ImageLoader

Implementation nằm trong providers/ và adapters/; chọn cái nào là việc của deps.py.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from PIL import Image

from .schemas import CandidateProduct, CandidateQuery, GarmentItem, Gender


@runtime_checkable
class ProductSearch(Protocol):
    name: str

    async def search(self, q: CandidateQuery) -> list[CandidateProduct]: ...


@runtime_checkable
class VisionProvider(Protocol):
    """C4 — tách món từ ảnh outfit mẫu."""

    name: str

    async def decompose(self, image: Image.Image, gender: Gender | None) -> list[GarmentItem]: ...


class RenderGarment(Protocol):
    slot: str
    image: Image.Image  # RGBA nếu đã tách nền


@runtime_checkable
class RenderProvider(Protocol):
    """C8 — mặc bộ đồ lên hình nhân. Trả ảnh PNG/JPEG dạng bytes."""

    name: str

    def available(self) -> bool: ...

    async def render(self, mannequin: Image.Image, garments: list[tuple[str, Image.Image]]) -> bytes: ...


@runtime_checkable
class Storage(Protocol):
    name: str

    async def put(self, path: str, data: bytes, content_type: str = "image/png") -> str:
        """Lưu file, trả URL công khai."""
        ...

    async def exists(self, path: str) -> bool: ...

    def public_url(self, path: str) -> str: ...

    def local_path_for_url(self, url: str) -> str | None:
        """Nếu URL trỏ vào storage local thì trả đường dẫn file (để đọc không qua HTTP)."""
        ...


@runtime_checkable
class JobStore(Protocol):
    """Lưu trạng thái render job + combo + cache render. Bắt buộc dùng chung (Upstash) khi >1 worker."""

    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_s: int = 3600) -> None: ...

    async def claim(self, key: str, ttl_s: int) -> bool: ...

    async def release(self, key: str) -> None: ...


@runtime_checkable
class ImageEmbedder(Protocol):
    """C5 — giao cho B. Vector cùng số chiều với cột products.image_embedding."""

    name: str
    dim: int

    def embed(self, image: Image.Image) -> list[float]: ...


@runtime_checkable
class BackgroundRemover(Protocol):
    name: str

    def remove(self, image: Image.Image) -> Image.Image: ...


@runtime_checkable
class ImageLoader(Protocol):
    async def load(self, url: str) -> Image.Image: ...
