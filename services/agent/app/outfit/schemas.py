"""Kiểu dữ liệu của module Outfit — cũng là hợp đồng API A ↔ C (C9).

Danh mục dùng đúng 7 giá trị chuẩn của B (app/pipeline/intent_parser.py):
tops, bottoms, outerwear, dresses, shoes, bags, accessories.
Khi chốt contracts/openapi.yaml, các model ở đây phải khớp 1-1 với schema trong đó.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field, field_validator, model_validator

from app.schemas.chat import UserProfileContext
from app.schemas.product import SlottedProduct, product_slot
from app.search_constraints import parse_vnd_price

Category = Literal["tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"]
Gender = Literal["male", "female", "unisex"]
Occasion = Literal["work", "casual", "date", "party", "sport"]
Style = Literal["sporty", "street", "casual", "smart_casual", "formal"]
StylingTheme = Literal["casual", "work", "date", "party", "sport", "old_money", "streetwear", "minimalist"]
Size = Literal["S", "M", "L", "XL"]
RenderStatus = Literal["queued", "running", "done", "failed"]

# Thứ tự slot khi vẽ / khi liệt kê
SLOT_ORDER: list[Category] = ["outerwear", "tops", "dresses", "bottoms", "shoes", "bags", "accessories"]


# ---------- Trace (debug) ----------
class TraceStep(BaseModel):
    name: str
    ms: float
    ok: bool = True
    detail: dict[str, Any] = Field(default_factory=dict)


# ---------- Sản phẩm ứng viên (nhận từ pipeline tìm kiếm của B) ----------
class CandidateProduct(SlottedProduct):
    """Tập con của ProductCard của B mà C cần. Adapter b_search.py ánh xạ từ ProductCard sang."""

    id: str
    source: str
    title: str
    brand: str | None = None
    category: Category
    gender: Gender | None = None
    price: int  # VNĐ, giá thực trả
    original_price: int | None = None
    url: str | None = None
    affiliate_url: str | None = None
    images: list[str] = Field(default_factory=list)
    rating: float | None = None
    rating_count: int | None = None
    sold_count: int | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)  # color, style, material, fit...

    @field_validator("price", mode="before")
    @classmethod
    def normalize_price(cls, value):
        if isinstance(value, str):
            return parse_vnd_price(value) or value
        return value


# ---------- Món đồ tách từ ảnh ----------
class GarmentItem(BaseModel):
    id: str
    category: Category
    color: str | None = None  # khóa màu chuẩn: black, white, olive... (xem rules.COLORS)
    color_hex: str | None = None
    material: str | None = None
    fit: str | None = None  # slim, regular, oversized...
    style: Style | None = None
    pattern: str | None = None  # solid, stripe, check, print...
    gender: Gender | None = None
    bbox: list[float] | None = Field(default=None, description="[x0,y0,x1,y1] tỉ lệ 0–1 trên ảnh gốc")
    image_url: str | None = Field(default=None, description="Ảnh cắt của món từ ảnh mẫu")
    confidence: float = 1.0
    locked: bool = False
    product: CandidateProduct | None = Field(
        default=None, description="Có khi người dùng bấm 'Phối đồ với món này' trên thẻ sản phẩm"
    )


class DecomposeRequest(BaseModel):
    image_url: str
    gender: Gender | None = None


class DecomposeResponse(BaseModel):
    source_image_url: str
    items: list[GarmentItem]
    provider: str
    latency_ms: float
    trace: list[TraceStep] | None = None


class CandidateQuery(BaseModel):
    category: Category
    keyword: str | None = None
    gender: Gender | None = None
    style: Style | None = None
    color: str | None = None
    occasion: str | None = None
    climate: str | None = None
    forbid_multipack: bool = False
    require_studio_ready: bool = False
    fast_mode: bool = False
    styling_theme: StylingTheme | None = None
    styling_style: str | None = None  # style blueprint key (Styling Assistant)
    styling_slot: Category | None = None  # outfit slot being filled; a hoodie (outerwear) can fill "tops"
    styling_tier: int = 1
    styling_trace_id: str | None = None
    price_max: int | None = None
    exclude_ids: list[str] = Field(default_factory=list)
    limit: int = 12


# ---------- Phối đồ ----------
class ComposeConstraints(BaseModel):
    budget: int | None = Field(default=None, ge=0, description="Ngân sách VNĐ cho phần phải mua thêm")
    occasion: Occasion | None = None
    climate: str | None = None
    prefer_wardrobe: bool = False


class ComposeRequest(BaseModel):
    items: list[GarmentItem] = Field(min_length=1, max_length=6)
    constraints: ComposeConstraints = Field(default_factory=ComposeConstraints)
    styling_assistant: bool = False
    user_preferences: UserProfileContext | None = None
    gender: Gender | None = None
    num_combos: int = Field(default=3, ge=1, le=6)
    seed: int | None = Field(default=None, description="Đổi seed = 'Shuffle lại'")
    style_query: str | None = Field(default=None, max_length=200)
    locale: Literal["vi", "en"] = "vi"
    include_flatlay: bool = Field(
        default=True,
        description="Set False from interactive Style Studio Shuffle to skip server-side Pillow flatlay upload",
    )
    fast_mode: bool = Field(
        default=False,
        description="Set True from interactive Style Studio Shuffle for sub-second Gemini/archetype planning & DB search",
    )

    @model_validator(mode="after")
    def validate_slots(self) -> ComposeRequest:
        slots = [product_slot(item.category, item.product.title if item.product else "") for item in self.items]
        if len(set(slots)) != len(slots) or len({item.id for item in self.items}) != len(slots):
            raise ValueError("Only one garment may occupy each outfit slot")
        if "full_body" in slots and ("top" in slots or "bottom" in slots):
            raise ValueError("A full-body garment replaces the top and bottom")
        return self


class ComboItem(BaseModel):
    slot: Category
    locked: bool
    source_item: GarmentItem | None = None  # món giữ lại từ ảnh mẫu
    product: CandidateProduct | None = None  # món mới trên sàn
    owned: bool = False  # đồ trong tủ (P1) → UI gắn nhãn "Đã có"

    @property
    def image_url(self) -> str | None:
        if self.product and self.product.images:
            return self.product.images[0]
        if self.source_item:
            return self.source_item.image_url
        return None

    @property
    def color(self) -> str | None:
        if self.product:
            return self.product.attributes.get("color")
        return self.source_item.color if self.source_item else None

    @property
    def style(self) -> str | None:
        if self.product:
            return self.product.attributes.get("style")
        return self.source_item.style if self.source_item else None


class ScoreBreakdown(BaseModel):
    color: float
    formality: float
    occasion: float
    total: float


class Combo(BaseModel):
    id: str
    items: list[ComboItem]
    within_budget: bool = True
    score: ScoreBreakdown
    reason: str
    flatlay_url: str | None = None

    @computed_field
    @property
    def total_price(self) -> int:
        """Tiền mua thêm (VNĐ), bỏ qua các món đã khóa hoặc đã có."""
        return sum(item.product.price for item in self.items if item.product and not item.locked and not item.owned)

    @computed_field
    @property
    def outfit_total(self) -> int:
        return sum(item.product.price for item in self.items if item.product)


class OutfitReference(BaseModel):
    title: str
    url: str


class OutfitPhotoReference(OutfitReference):
    image_url: str
    provider: Literal["google_images", "editorial"]
    query: str


class ComposeResponse(BaseModel):
    combos: list[Combo]
    relaxed_constraints: list[str] = Field(default_factory=list)
    unavailable_slot_ids: list[str] = Field(default_factory=list)
    latency_ms: float
    trace: list[TraceStep] | None = None
    references: list[OutfitReference] = Field(default_factory=list)
    reference_status: Literal["used", "unavailable"] | None = None
    style_summary: str | None = None
    assistant_style: StylingTheme | None = None
    assistant_style_label: str | None = None  # display header for styles outside the base themes (e.g. "Y2K")
    assistant_budget: int | None = None
    assistant_gender: Gender | None = None
    reference_photo: OutfitPhotoReference | None = None


# ---------- Hình nhân ----------
class Mannequin(BaseModel):
    id: str
    gender: Literal["male", "female"]
    height_band: Literal["short", "medium", "tall"]
    body_shape: Literal["slim", "regular", "broad", "plus"]
    image_url: str


class BodyProfile(BaseModel):
    gender: Gender | None = None
    height_cm: float | None = Field(default=None, ge=120, le=220)
    weight_kg: float | None = Field(default=None, ge=30, le=200)
    size: Size | None = None


# ---------- Render ----------
class RenderRequest(BaseModel):
    combo_id: str | None = None
    combo: Combo | None = None
    mannequin_id: str
    force: bool = Field(default=False, description="Bỏ qua cache, render lại (debug / benchmark)")

    @model_validator(mode="after")
    def _need_combo(self) -> RenderRequest:
        if not self.combo_id and not self.combo:
            raise ValueError("Cần combo_id hoặc combo")
        return self


AI_LABEL_VI = "Ảnh minh họa do AI tạo — độ vừa thực tế hãy xem bảng size của shop"


class RenderJob(BaseModel):
    render_id: str
    status: RenderStatus
    step: str = "queued"  # queued → preparing → removing_background → rendering:<provider> → uploading → done
    mannequin_id: str
    combo_id: str
    image_url: str | None = None
    fallback_flatlay_url: str | None = None
    provider: str | None = None
    cached: bool = False
    duration_ms: float | None = None
    error: str | None = None
    ai_label: str = AI_LABEL_VI
    trace: list[TraceStep] = Field(default_factory=list)
