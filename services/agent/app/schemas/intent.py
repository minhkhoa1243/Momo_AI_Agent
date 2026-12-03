from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.schemas.product import ProductSource


class ChipType(StrEnum):
    CHEAPEST = "cheapest"
    PREMIUM = "premium"
    TOP_RATED = "top_rated"
    BEST_SELLING = "best_selling"


class ClarifyQuestion(BaseModel):
    """At most 1 clarifying question with quick-reply chips (Overview §3.1)."""

    question: str
    reason: str
    quick_replies: list[str] = Field(default_factory=list)


class ParsedIntent(BaseModel):
    """Structured query extracted from natural language Vietnamese/English input (B6)."""

    raw_query: str
    locale: str = "vi"
    category: str | None = Field(
        default=None,
        description="One of: tops, bottoms, outerwear, dresses, shoes, bags, accessories",
    )
    keywords_vi: list[str] = Field(default_factory=list)
    keywords_en: list[str] = Field(default_factory=list)
    brand: str | None = None
    gender: str | None = Field(default=None, description="male, female, or unisex")
    color: str | None = None
    exclude_colors: list[str] = Field(default_factory=list)
    preferred_styles: list[str] = Field(default_factory=list)
    preferred_colors: list[str] = Field(default_factory=list)
    avoided_colors: list[str] = Field(default_factory=list)
    preferred_sources: list[ProductSource] = Field(default_factory=list)
    material: str | None = None
    style: str | None = None
    fit: str | None = None
    size: str | None = None
    occasion: str | None = None
    climate: str | None = Field(default=None, description="hot, mild, cold, or all_season")
    exclude_subcategories: list[str] = Field(default_factory=list)
    forbid_multipack: bool = False
    require_studio_ready: bool = False
    price_min: int | None = Field(default=None, ge=0)
    price_max: int | None = Field(default=None, ge=0)
    chips: list[ChipType] = Field(default_factory=list)
    include_sources: list[ProductSource] = Field(default_factory=list)
    exclude_sources: list[ProductSource] = Field(default_factory=list)
    is_refinement: bool = False
    is_conversational: bool = Field(
        default=False,
        description="True when the message is smalltalk, greeting, acknowledgement, profanity, or not a shopping search",
    )
    conversational_reply: str | None = Field(
        default=None,
        description="Short natural reply when is_conversational=True (skips product search)",
    )
    assumptions: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarify: ClarifyQuestion | None = None

    @model_validator(mode="after")
    def enforce_exclusive_chips(self) -> "ParsedIntent":
        """Overview §3.2: 'cheapest' and 'premium' are mutually exclusive."""
        if ChipType.CHEAPEST in self.chips and ChipType.PREMIUM in self.chips:
            # Keep whichever appeared last in the user's explicit selection
            last_cheap = max(i for i, c in enumerate(self.chips) if c == ChipType.CHEAPEST)
            last_prem = max(i for i, c in enumerate(self.chips) if c == ChipType.PREMIUM)
            drop = ChipType.CHEAPEST if last_prem > last_cheap else ChipType.PREMIUM
            self.chips = [c for c in self.chips if c != drop]
        # Deduplicate while preserving order
        seen: set[ChipType] = set()
        deduped: list[ChipType] = []
        for c in self.chips:
            if c not in seen:
                seen.add(c)
                deduped.append(c)
        self.chips = deduped
        return self
