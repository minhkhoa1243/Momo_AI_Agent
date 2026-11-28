from pydantic import BaseModel, Field


class SizeChartRow(BaseModel):
    size: str = Field(..., description="e.g. S, M, L, XL, 28, 29")
    height_cm_range: str | None = None
    weight_kg_range: str | None = None
    chest_cm: str | None = None
    waist_cm: str | None = None
    length_cm: str | None = None


class URLParseRequest(BaseModel):
    url: str = Field(..., min_length=8)
    save_to_catalog: bool = False


class ExtractedProduct(BaseModel):
    """Structured output returned by the Hybrid Agentic Web Extractor."""

    url: str
    title: str
    brand: str | None = None
    category: str = "tops"
    price: int = 0
    original_price: int | None = None
    currency: str = "VND"
    shop_name: str = ""
    images: list[str] = Field(default_factory=list)
    color: str | None = None
    material: str | None = None
    fit: str | None = None
    gender: str | None = None
    sizes: list[str] = Field(default_factory=list)
    size_chart: list[SizeChartRow] = Field(default_factory=list)
    extraction_engine: str = "httpx_bs4"
    saved_product_id: str | None = None
