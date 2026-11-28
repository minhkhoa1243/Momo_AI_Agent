from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.extract import SizeChartRow


class DOMElement(BaseModel):
    """Compact interactive DOM element indexed for visual + DOM multimodal reasoning."""

    id: int
    tag: str
    role: str | None = None
    text: str = ""
    placeholder: str | None = None
    href: str | None = None
    aria_label: str | None = None
    is_selected: bool = False
    element_kind: Literal["input", "button", "link", "variant_color", "variant_size", "size_chart", "other"] = "other"


class TabInfo(BaseModel):
    index: int
    url: str
    title: str = ""
    is_active: bool = False


class VisualObservation(BaseModel):
    """Combined Screenshot + Compact DOM + Multi-Tab snapshot seen by the Visual Browser Agent."""

    active_tab: int = 0
    url: str = ""
    title: str = ""
    tabs: list[TabInfo] = Field(default_factory=list)
    dom_elements: list[DOMElement] = Field(default_factory=list)
    visible_text_excerpt: str = ""
    json_ld_product: dict[str, Any] = Field(default_factory=dict)
    selected_color: str | None = None
    selected_size: str | None = None
    detected_price: int | None = None
    detected_original_price: int | None = None
    detected_images: list[str] = Field(default_factory=list)
    detected_size_chart: list[SizeChartRow] = Field(default_factory=list)
    screenshot_png_b64: str | None = None
    captcha_or_login_detected: bool = False
    blocked_reason: str | None = None


class VisualAction(BaseModel):
    """One interactive step chosen by the Visual Browser Agent."""

    action_type: Literal[
        "navigate",
        "open_tab",
        "switch_tab",
        "click",
        "type_text",
        "scroll",
        "extract_product",
        "finish",
    ]
    element_id: int | None = None
    url: str | None = None
    text: str | None = None
    press_enter: bool = True
    tab_index: int | None = None
    direction: Literal["down", "up"] = "down"
    pixels: int = 600
    reasoning: str = ""


class BrowserStepTrace(BaseModel):
    step: int
    tab_index: int
    url: str
    action: VisualAction
    result: str
    had_screenshot: bool = False


class ExtractedTabProduct(BaseModel):
    """Verified product extracted from an open browser tab after variant interaction."""

    tab_index: int
    url: str
    source_domain: str
    title: str
    brand: str | None = None
    category: str = "outerwear"
    price: int = 0
    original_price: int | None = None
    currency: str = "VND"
    selected_color: str | None = None
    selected_size: str | None = None
    available_colors: list[str] = Field(default_factory=list)
    available_sizes: list[str] = Field(default_factory=list)
    size_chart: list[SizeChartRow] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list)
    shop_name: str = ""
    verified_match: bool = True
    saved_product_id: str | None = None


class VisualBrowseRequest(BaseModel):
    query: str = Field(..., min_length=2)
    start_urls: list[str] = Field(
        default_factory=list, description="Optional target store/marketplace URLs to inspect or compare across tabs"
    )
    target_color: str | None = None
    target_size: str | None = None
    price_max: int | None = Field(default=None, ge=0)
    compare_multi_tab: bool = True
    max_steps: int = Field(default=10, ge=1, le=25)
    headless: bool = True
    use_harness2: bool = True
    save_to_catalog: bool = False


class VisualBrowseResponse(BaseModel):
    status: Literal["completed", "captcha_or_login_blocked", "partial", "failed"] = "completed"
    query: str
    products: list[ExtractedTabProduct] = Field(default_factory=list)
    best_price_summary: str | None = None
    tabs_visited: list[TabInfo] = Field(default_factory=list)
    steps: list[BrowserStepTrace] = Field(default_factory=list)
    harness_skills_used: list[str] = Field(default_factory=list)
    blocked_reason: str | None = None
    latency_ms: int = 0
    llm_mode: str = "full_cloud"


class HarnessEvolveRequest(BaseModel):
    query: str = Field(..., min_length=2)
    start_urls: list[str] = Field(default_factory=list)
    target_color: str | None = None
    target_size: str | None = None
    compare_multi_tab: bool = True
    use_mock_browser: bool = False
