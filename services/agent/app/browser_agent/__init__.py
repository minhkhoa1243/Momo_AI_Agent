"""Full Visual Computer/Browser Agent (Playwright Screenshot + DOM + Multi-Tab)."""

from app.browser_agent.agent import VisualBrowserAgent
from app.browser_agent.controller import (
    BrowserBackend,
    MockVisualBrowserBackend,
    PlaywrightVisualBackend,
    is_playwright_installed,
)
from app.browser_agent.schemas import (
    BrowserStepTrace,
    DOMElement,
    ExtractedTabProduct,
    HarnessEvolveRequest,
    TabInfo,
    VisualAction,
    VisualBrowseRequest,
    VisualBrowseResponse,
    VisualObservation,
)

__all__ = [
    "BrowserBackend",
    "BrowserStepTrace",
    "DOMElement",
    "ExtractedTabProduct",
    "HarnessEvolveRequest",
    "MockVisualBrowserBackend",
    "PlaywrightVisualBackend",
    "TabInfo",
    "VisualAction",
    "VisualBrowseRequest",
    "VisualBrowseResponse",
    "VisualBrowserAgent",
    "VisualObservation",
    "is_playwright_installed",
]
