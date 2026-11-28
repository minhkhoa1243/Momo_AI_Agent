"""Nguồn ứng viên sản phẩm cho phối đồ (find_alternatives — Overview §4.1 bước 4).

- FixtureProductSearch: đọc fixtures/products_sample.json (dữ liệu GIẢ để dev, link example.com).
- BPipelineProductSearch: gọi pipeline tìm kiếm của B. Đây là ĐIỂM GHÉP DUY NHẤT với code B;
  chỉ cần sửa hàm _to_b_request / _from_b_card cho khớp app/schemas/*.py của B.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..schemas import CandidateProduct, CandidateQuery

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "products_sample.json"


class FixtureProductSearch:
    name = "fixtures"

    def __init__(self, image_url_for: Any = None, path: Path = FIXTURE):
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.products = [CandidateProduct.model_validate(p) for p in raw]
        if image_url_for:
            for p in self.products:
                if not p.images:
                    p.images = [image_url_for(p.id)]

    async def search(self, q: CandidateQuery) -> list[CandidateProduct]:
        out = []
        for p in self.products:
            if p.category != q.category or p.id in q.exclude_ids:
                continue
            if q.gender and q.gender != "unisex" and p.gender not in (q.gender, "unisex", None):
                continue
            if q.price_max is not None and p.price > q.price_max:
                continue
            out.append(p)
        # giống B: ưu tiên đúng style rồi tới đánh giá/lượt bán
        out.sort(key=lambda p: (p.attributes.get("style") != q.style, -(p.rating or 0), -(p.sold_count or 0)))
        return out[: q.limit]


class BPipelineProductSearch:
    """Nối vào pipeline của B (B11 làm cùng C).

    Theo tài liệu 01 của B, pipeline nằm ở app/pipeline/ (parallel_search → ranking). Khi ghép repo:
    1. Import hàm/lớp tìm kiếm của B trong __init__.
    2. Viết _to_b_request: CandidateQuery → ParsedIntent (category, gender, price_max, style→keywords).
    3. Viết _from_b_card: ProductCard → CandidateProduct (attributes.color/style lấy từ attributes JSON).
    Toàn bộ phần còn lại của module Outfit không phải sửa.
    """

    name = "b_pipeline"

    def __init__(self) -> None:
        try:
            from app.pipeline import parallel_search  # type: ignore  # noqa: F401  (chỉ có trong repo B)
        except ImportError as e:
            raise RuntimeError(
                "PRODUCT_SEARCH=b_pipeline chỉ chạy được bên trong repo của B (services/agent). "
                "Chạy riêng module C thì dùng PRODUCT_SEARCH=fixtures."
            ) from e
        self._ps = parallel_search

    def _to_b_request(self, q: CandidateQuery) -> Any:
        raise NotImplementedError("TODO khi ghép repo B — xem docstring")

    def _from_b_card(self, card: Any) -> CandidateProduct:
        raise NotImplementedError("TODO khi ghép repo B — xem docstring")

    async def search(self, q: CandidateQuery) -> list[CandidateProduct]:
        raise NotImplementedError("TODO khi ghép repo B — xem docstring")
