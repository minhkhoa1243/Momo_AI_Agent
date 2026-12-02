from typing import Any

from pydantic import BaseModel, Field

from app.schemas.intent import ChipType
from app.schemas.product import ProductSource


class UserProfileContext(BaseModel):
    gender: str | None = None
    height_cm: int | None = None
    weight_kg: int | None = None
    size: str | None = None
    styles: list[str] = Field(default_factory=list)
    default_budget: int | None = None
    preferred_sources: list[ProductSource] = Field(default_factory=list)


class ChatMessage(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class ChatStreamRequest(BaseModel):
    conversation_id: str | None = None
    user_id: str | None = None
    message: str = Field(..., min_length=1)
    image_data: str | None = Field(default=None, max_length=1_200_000, repr=False)
    history: list[ChatMessage] = Field(default_factory=list)
    previous_intent: dict[str, Any] | None = None
    chips: list[ChipType] = Field(default_factory=list)
    price_min: int | None = Field(default=None, ge=0)
    price_max: int | None = Field(default=None, ge=0)
    sources: list[ProductSource] = Field(default_factory=list)
    locale: str = Field(default="vi", pattern="^(vi|en)$")
    profile: UserProfileContext | None = None
    limit: int = Field(default=8, ge=1, le=20)
