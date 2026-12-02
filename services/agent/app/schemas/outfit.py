from typing import Any

from pydantic import BaseModel, Field

from app.schemas.product import ProductCard


class OutfitItemSpec(BaseModel):
    slot: str = Field(..., description="tops, outerwear, bottoms, dresses, shoes, bags, accessories")
    title: str = ""
    category: str | None = None
    color: str | None = None
    material: str | None = None
    fit: str | None = None
    style: str | None = None
    gender: str | None = None
    price: int = 0
    product_id: str | None = None
    wardrobe_id: str | None = None
    image_url: str | None = None
    buy_url: str | None = None
    locked: bool = False


class FindAlternativesRequest(BaseModel):
    slot: str
    target_attributes: dict[str, Any] = Field(default_factory=dict)
    budget_max: int | None = Field(default=None, ge=0)
    occasion: str | None = None
    gender: str | None = None
    prefer_wardrobe: bool = True
    wardrobe_items: list[OutfitItemSpec] = Field(default_factory=list)
    limit: int = Field(default=6, ge=1, le=20)


class OutfitCandidate(BaseModel):
    origin: str = Field(..., pattern="^(wardrobe|marketplace)$")
    slot: str
    title: str
    color: str | None = None
    style: str | None = None
    price: int = 0
    image_url: str | None = None
    buy_url: str | None = None
    source: str | None = None
    wardrobe_id: str | None = None
    product: ProductCard | None = None


class FindAlternativesResponse(BaseModel):
    slot: str
    candidates: list[OutfitCandidate]


class ComposeOutfitsRequest(BaseModel):
    locked_items: list[OutfitItemSpec] = Field(default_factory=list)
    candidate_slots: dict[str, list[OutfitCandidate]] = Field(default_factory=dict)
    budget_max: int | None = Field(default=None, ge=0)
    occasion: str = "casual"
    num_combos: int = Field(default=3, ge=1, le=4)


class OutfitCombo(BaseModel):
    combo_id: str
    items: list[OutfitItemSpec]
    total_new_price: int
    harmony_score: float
    reason: str
    occasion_fit: str


class ComposeOutfitsResponse(BaseModel):
    combos: list[OutfitCombo]
