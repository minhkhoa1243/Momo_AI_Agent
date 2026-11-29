from __future__ import annotations

import base64
import importlib.util
import logging
import re
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlparse

from app.browser_agent.schemas import DOMElement, TabInfo, VisualAction, VisualObservation
from app.connectors.agentic_extractor import UnsafeURLError, validate_public_http_url
from app.schemas.extract import SizeChartRow

logger = logging.getLogger(__name__)

# Minimal valid 1x1 PNG bytes for deterministic mock screenshots in unit tests
_TINY_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

CAPTCHA_MARKERS = (
    "verify you are human",
    "xác minh bạn không phải robot",
    "cloudflare turnstile",
    "g-recaptcha",
    "hcaptcha",
    "captcha",
    "slide to complete the puzzle",
    "kéo thanh trượt",
)

# Injected into Playwright active page to index visible interactive DOM elements & extract JSON-LD
_DOM_INDEXER_JS = """() => {
  const selectors = [
    'input:not([type="hidden"])',
    'button',
    'a[href]',
    'select',
    '[role="button"]',
    '[role="option"]',
    '[role="radio"]',
    'label[for]'
  ];
  const nodes = Array.from(document.querySelectorAll(selectors.join(',')));
  const items = [];
  let idx = 1;
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (rect.width < 4 || rect.height < 4) continue;
    const style = window.getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const text = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('title') || '').trim().replace(/\\s+/g, ' ');
    const placeholder = el.getAttribute('placeholder') || null;
    const href = el.tagName === 'A' ? (el.href || null) : null;
    if (!text && !placeholder && !href) continue;
    el.setAttribute('data-momo-id', String(idx));
    const cls = (el.className || '').toString().toLowerCase();
    const aria = (el.getAttribute('aria-label') || '').toLowerCase();
    const isSelected = (
      el.getAttribute('aria-checked') === 'true' ||
      el.getAttribute('aria-pressed') === 'true' ||
      cls.includes('active') || cls.includes('selected')
    );
    items.push({
      id: idx,
      tag: el.tagName.toLowerCase(),
      role: el.getAttribute('role') || null,
      text: text.slice(0, 90),
      placeholder: placeholder ? placeholder.slice(0, 60) : null,
      href: href ? href.slice(0, 240) : null,
      aria_label: aria ? aria.slice(0, 60) : null,
      is_selected: isSelected
    });
    idx += 1;
    if (idx > 65) break;
  }

  let jsonLd = {};
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try {
      const parsed = JSON.parse(s.textContent || '{}');
      const list = Array.isArray(parsed) ? parsed : (parsed['@graph'] || [parsed]);
      for (const n of list) {
        if (n && (n['@type'] === 'Product' || (Array.isArray(n['@type']) && n['@type'].includes('Product')))) {
          jsonLd = n;
          break;
        }
      }
    } catch (_) {}
  }

  const imgs = Array.from(document.querySelectorAll('img[src]'))
    .map(i => i.src)
    .filter(s => s && s.startsWith('http') && !s.includes('logo') && !s.includes('icon'))
    .slice(0, 5);

  const tables = [];
  for (const tbl of document.querySelectorAll('table')) {
    const txt = (tbl.innerText || '').toLowerCase();
    if (txt.includes('size') || txt.includes('chiều cao') || txt.includes('cân nặng') || txt.includes('ngực')) {
      const rows = Array.from(tbl.querySelectorAll('tr')).map(tr =>
        Array.from(tr.querySelectorAll('th,td')).map(td => (td.innerText || '').trim())
      );
      if (rows.length >= 2) {
        tables.push(rows);
        break;
      }
    }
  }

  const bodyText = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').slice(0, 2200);
  return { items, jsonLd, imgs, tables, bodyText, title: document.title || '' };
}"""


def is_playwright_installed() -> bool:
    return importlib.util.find_spec("playwright") is not None


def _classify_element_kind(el: dict[str, Any]) -> str:
    tag = (el.get("tag") or "").lower()
    text = f"{el.get('text') or ''} {el.get('aria_label') or ''}".lower().strip()
    if tag == "input":
        return "input"
    if any(k in text for k in ("bảng size", "hướng dẫn chọn size", "size chart", "size guide")):
        return "size_chart"
    if re.fullmatch(r"(xs|s|m|l|xl|xxl|2xl|3xl|freesize|2[6-9]|3[0-9]|4[0-5])", text):
        return "variant_size"
    if (
        any(
            k in text
            for k in (
                "màu ",
                "đen",
                "trắng",
                "rêu",
                "xám",
                "nâu",
                "be",
                "kem",
                "xanh",
                "black",
                "white",
                "olive",
                "gray",
            )
        )
        and len(text) <= 28
    ):
        return "variant_color"
    if tag == "a":
        return "link"
    if tag == "button" or el.get("role") == "button":
        return "button"
    return "other"


def _parse_vnd_from_text(text: str) -> int | None:
    m = re.search(r"(\d{2,3}(?:[.,]\d{3})+)\s*(?:₫|đ|vnd|vnđ)", text, flags=re.IGNORECASE)
    if not m:
        return None
    digits = re.sub(r"[^\d]", "", m.group(1))
    return int(digits) if digits else None


def _parse_size_tables(tables: list[list[list[str]]]) -> list[SizeChartRow]:
    out: list[SizeChartRow] = []
    if not tables:
        return out
    rows = tables[0]
    headers = [h.lower() for h in rows[0]]
    for cells in rows[1:]:
        if not cells:
            continue
        label = cells[0].strip().upper()
        if not label or len(label) > 10:
            continue
        item = SizeChartRow(size=label)
        for idx, val in enumerate(cells[1:], start=1):
            hdr = headers[idx] if idx < len(headers) else ""
            if any(k in hdr for k in ("cao", "height")):
                item.height_cm_range = val
            elif any(k in hdr for k in ("nặng", "cân", "weight")):
                item.weight_kg_range = val
            elif any(k in hdr for k in ("ngực", "chest", "rộng")):
                item.chest_cm = val
            elif any(k in hdr for k in ("eo", "waist")):
                item.waist_cm = val
            elif any(k in hdr for k in ("dài", "length")):
                item.length_cm = val
        out.append(item)
    return out


class BrowserBackend(ABC):
    """Abstract multi-tab visual browser interface (Playwright real browser or deterministic mock)."""

    @abstractmethod
    async def start(self, headless: bool = True) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def observe(self) -> VisualObservation: ...

    @abstractmethod
    async def execute_action(self, action: VisualAction) -> str: ...


class PlaywrightVisualBackend(BrowserBackend):
    """
    Real multi-tab Chromium Visual Browser Controller via `playwright.async_api`.
    - Captures viewport PNG screenshots + numbered interactive DOM elements.
    - Supports opening multiple tabs for live cross-site comparison & clicking color/size swatches.
    - Enforces `validate_public_http_url` SSRF protection before every navigation.
    - Detects CAPTCHA / anti-bot challenges and stops cleanly without attempting bypass.
    """

    def __init__(self, timeout_ms: int = 20_000):
        self._timeout_ms = timeout_ms
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._pages: list[Any] = []
        self._active_idx: int = 0

    async def start(self, headless: bool = True) -> None:
        if not is_playwright_installed():
            raise RuntimeError(
                "Playwright is not installed. Run `uv sync --extra local-agent && uv run playwright install chromium`."
            )
        from playwright.async_api import async_playwright  # type: ignore[import-not-found]

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(headless=headless)
        self._context = await self._browser.new_context(
            viewport={"width": 1280, "height": 840},
            locale="vi-VN",
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
        )
        page = await self._context.new_page()
        page.set_default_timeout(self._timeout_ms)
        self._pages = [page]
        self._active_idx = 0

    async def close(self) -> None:
        try:
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._pw:
                await self._pw.stop()
        except Exception as exc:
            logger.debug("Playwright shutdown error: %s", exc)
        finally:
            self._pages = []

    @property
    def active_page(self) -> Any:
        return self._pages[self._active_idx]

    async def observe(self) -> VisualObservation:
        page = self.active_page
        tabs: list[TabInfo] = []
        for idx, p in enumerate(self._pages):
            try:
                t_title = await p.title()
            except Exception:
                t_title = ""
            tabs.append(TabInfo(index=idx, url=p.url, title=t_title, is_active=(idx == self._active_idx)))

        try:
            raw = await page.evaluate(_DOM_INDEXER_JS)
        except Exception as exc:
            logger.warning("DOM snapshot failed on %s: %s", page.url, exc)
            raw = {"items": [], "jsonLd": {}, "imgs": [], "tables": [], "bodyText": "", "title": ""}

        try:
            shot_bytes = await page.screenshot(type="png", full_page=False)
            shot_b64 = base64.b64encode(shot_bytes).decode("ascii")
        except Exception:
            shot_b64 = None

        body_lower = (raw.get("bodyText") or "").lower()
        captcha_hit = next((m for m in CAPTCHA_MARKERS if m in body_lower), None)

        dom_elements: list[DOMElement] = []
        selected_color: str | None = None
        selected_size: str | None = None
        for item in raw.get("items") or []:
            kind = _classify_element_kind(item)
            el = DOMElement(
                id=int(item["id"]),
                tag=str(item["tag"]),
                role=item.get("role"),
                text=str(item.get("text") or ""),
                placeholder=item.get("placeholder"),
                href=item.get("href"),
                aria_label=item.get("aria_label"),
                is_selected=bool(item.get("is_selected")),
                element_kind=kind,  # type: ignore[arg-type]
            )
            dom_elements.append(el)
            if el.is_selected and kind == "variant_color" and not selected_color:
                selected_color = el.text
            if el.is_selected and kind == "variant_size" and not selected_size:
                selected_size = el.text

        json_ld = raw.get("jsonLd") or {}
        offers = json_ld.get("offers") or {}
        if isinstance(offers, list) and offers:
            offers = offers[0]
        ld_price = None
        if isinstance(offers, dict) and offers.get("price") is not None:
            try:
                ld_price = int(round(float(str(offers["price"]).replace(",", ""))))
            except ValueError:
                ld_price = None
        detected_price = _parse_vnd_from_text(raw.get("bodyText") or "") or ld_price

        return VisualObservation(
            active_tab=self._active_idx,
            url=page.url,
            title=raw.get("title") or "",
            tabs=tabs,
            dom_elements=dom_elements,
            visible_text_excerpt=(raw.get("bodyText") or "")[:1800],
            json_ld_product=json_ld if isinstance(json_ld, dict) else {},
            selected_color=selected_color,
            selected_size=selected_size,
            detected_price=detected_price,
            detected_images=list(raw.get("imgs") or []),
            detected_size_chart=_parse_size_tables(raw.get("tables") or []),
            screenshot_png_b64=shot_b64,
            captcha_or_login_detected=bool(captcha_hit),
            blocked_reason=f"Detected anti-bot/CAPTCHA gate ({captcha_hit}); stopped per safety policy."
            if captcha_hit
            else None,
        )

    async def execute_action(self, action: VisualAction) -> str:
        if action.action_type == "navigate":
            if not action.url:
                return "error: navigate requires url"
            try:
                await validate_public_http_url(action.url)
            except UnsafeURLError as exc:
                return f"blocked_ssrf: {exc}"
            await self.active_page.goto(action.url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            return f"navigated to {self.active_page.url}"

        if action.action_type == "open_tab":
            if not action.url:
                return "error: open_tab requires url"
            try:
                await validate_public_http_url(action.url)
            except UnsafeURLError as exc:
                return f"blocked_ssrf: {exc}"
            new_page = await self._context.new_page()
            new_page.set_default_timeout(self._timeout_ms)
            await new_page.goto(action.url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            self._pages.append(new_page)
            self._active_idx = len(self._pages) - 1
            return f"opened tab {self._active_idx}: {new_page.url}"

        if action.action_type == "switch_tab":
            if action.tab_index is None or not (0 <= action.tab_index < len(self._pages)):
                return f"error: invalid tab_index {action.tab_index}"
            self._active_idx = action.tab_index
            await self.active_page.bring_to_front()
            return f"switched to tab {self._active_idx}: {self.active_page.url}"

        if action.action_type == "click":
            if action.element_id is None:
                return "error: click requires element_id"
            locator = self.active_page.locator(f'[data-momo-id="{action.element_id}"]').first
            await locator.click(timeout=min(self._timeout_ms, 8000))
            await self.active_page.wait_for_timeout(400)
            return f"clicked element [{action.element_id}]"

        if action.action_type == "type_text":
            if action.element_id is None or action.text is None:
                return "error: type_text requires element_id and text"
            locator = self.active_page.locator(f'[data-momo-id="{action.element_id}"]').first
            await locator.fill(action.text, timeout=min(self._timeout_ms, 8000))
            if action.press_enter:
                await locator.press("Enter")
                await self.active_page.wait_for_timeout(600)
            return f"typed '{action.text}' into [{action.element_id}]"

        if action.action_type == "scroll":
            delta = action.pixels if action.direction == "down" else -action.pixels
            await self.active_page.mouse.wheel(0, delta)
            await self.active_page.wait_for_timeout(300)
            return f"scrolled {action.direction} {action.pixels}px"

        return f"noop: {action.action_type}"


class MockVisualBrowserBackend(BrowserBackend):
    """
    Deterministic multi-tab Vietnamese fashion storefront simulator for tests & local demos.
    Simulates real variant clicks (color + size changing active price/selection), size-chart modal,
    multi-tab cross-site price comparison, and CAPTCHA-blocking safety tests.
    """

    def __init__(self, simulate_captcha_domain: str | None = None):
        self._simulate_captcha_domain = simulate_captcha_domain
        self._tabs: list[dict[str, Any]] = []
        self._active_idx: int = 0

    async def start(self, headless: bool = True) -> None:
        self._tabs = [
            {
                "url": "about:blank",
                "title": "New Tab",
                "selected_color": None,
                "selected_size": None,
                "size_chart_open": False,
                "scrolled": False,
            }
        ]
        self._active_idx = 0

    async def close(self) -> None:
        self._tabs = []

    def _site_fixture(self, url: str) -> dict[str, Any]:
        domain = urlparse(url).netloc.replace("www.", "").lower()
        if "tiki.vn" in domain:
            return {
                "title": "Áo Khoác Bomber Nam Coolmate Excool Chống Nước",
                "brand": "Coolmate",
                "base_price": 419000,
                "original_price": 549000,
                "shop_name": "Coolmate Flagship Tiki",
                "colors": ["Màu Rêu", "Màu Đen"],
                "sizes": ["M", "L", "XL"],
                "image": "https://placehold.co/600x800/3f4f3c/f8fafc.png?text=tiki-bomber",
            }
        return {
            "title": "Áo Khoác Bomber Nam Coolmate Excool Chống Nước",
            "brand": "Coolmate",
            "base_price": 449000,
            "original_price": 549000,
            "shop_name": f"{domain or 'Coolmate'} Official",
            "colors": ["Màu Rêu", "Màu Đen"],
            "sizes": ["S", "M", "L", "XL"],
            "image": "https://placehold.co/600x800/1e293b/f8fafc.png?text=local-bomber",
        }

    async def observe(self) -> VisualObservation:
        tab = self._tabs[self._active_idx]
        url = tab["url"]
        domain = urlparse(url).netloc.replace("www.", "").lower()
        tabs_info = [
            TabInfo(index=i, url=t["url"], title=t["title"], is_active=(i == self._active_idx))
            for i, t in enumerate(self._tabs)
        ]

        if self._simulate_captcha_domain and self._simulate_captcha_domain in domain:
            return VisualObservation(
                active_tab=self._active_idx,
                url=url,
                title="Security Check",
                tabs=tabs_info,
                visible_text_excerpt="Please verify you are human (CAPTCHA)",
                screenshot_png_b64=_TINY_PNG_B64,
                captcha_or_login_detected=True,
                blocked_reason=f"Detected anti-bot/CAPTCHA gate on {domain}; stopped per safety policy.",
            )

        if url == "about:blank":
            return VisualObservation(
                active_tab=self._active_idx,
                url=url,
                title="New Tab",
                tabs=tabs_info,
                screenshot_png_b64=_TINY_PNG_B64,
            )

        fx = self._site_fixture(url)
        price = fx["base_price"] + (10000 if tab["selected_color"] == "Màu Đen" else 0)
        dom: list[DOMElement] = []
        eid = 1
        for c in fx["colors"]:
            dom.append(
                DOMElement(
                    id=eid,
                    tag="button",
                    role="radio",
                    text=c,
                    is_selected=(tab["selected_color"] == c),
                    element_kind="variant_color",
                )
            )
            eid += 1
        for s in fx["sizes"]:
            dom.append(
                DOMElement(
                    id=eid,
                    tag="button",
                    role="radio",
                    text=s,
                    is_selected=(tab["selected_size"] == s),
                    element_kind="variant_size",
                )
            )
            eid += 1
        dom.append(
            DOMElement(
                id=eid,
                tag="button",
                role="button",
                text="Bảng size",
                is_selected=tab["size_chart_open"],
                element_kind="size_chart",
            )
        )

        size_chart = (
            [
                SizeChartRow(size="M", height_cm_range="165-172", weight_kg_range="58-65", chest_cm="106"),
                SizeChartRow(size="L", height_cm_range="172-178", weight_kg_range="65-73", chest_cm="112"),
                SizeChartRow(size="XL", height_cm_range="178-184", weight_kg_range="73-82", chest_cm="118"),
            ]
            if (tab["size_chart_open"] or tab["scrolled"])
            else []
        )

        return VisualObservation(
            active_tab=self._active_idx,
            url=url,
            title=fx["title"],
            tabs=tabs_info,
            dom_elements=dom,
            visible_text_excerpt=f"{fx['title']} - Giá {price:,}đ - {fx['shop_name']}",
            json_ld_product={
                "@type": "Product",
                "name": fx["title"],
                "brand": {"@type": "Brand", "name": fx["brand"]},
                "offers": {"@type": "Offer", "price": str(price), "priceCurrency": "VND"},
            },
            selected_color=tab["selected_color"],
            selected_size=tab["selected_size"],
            detected_price=price,
            detected_original_price=fx["original_price"],
            detected_images=[fx["image"]],
            detected_size_chart=size_chart,
            screenshot_png_b64=_TINY_PNG_B64,
        )

    async def execute_action(self, action: VisualAction) -> str:
        if action.action_type == "navigate":
            if not action.url:
                return "error: missing url"
            tab = self._tabs[self._active_idx]
            tab["url"] = action.url
            tab["title"] = self._site_fixture(action.url)["title"]
            tab["selected_color"] = None
            tab["selected_size"] = None
            tab["size_chart_open"] = False
            tab["scrolled"] = False
            return f"navigated to {action.url}"

        if action.action_type == "open_tab":
            if not action.url:
                return "error: missing url"
            self._tabs.append(
                {
                    "url": action.url,
                    "title": self._site_fixture(action.url)["title"],
                    "selected_color": None,
                    "selected_size": None,
                    "size_chart_open": False,
                    "scrolled": False,
                }
            )
            self._active_idx = len(self._tabs) - 1
            return f"opened tab {self._active_idx}: {action.url}"

        if action.action_type == "switch_tab":
            if action.tab_index is None or not (0 <= action.tab_index < len(self._tabs)):
                return "error: invalid tab"
            self._active_idx = action.tab_index
            return f"switched to tab {self._active_idx}"

        if action.action_type == "click":
            obs = await self.observe()
            target = next((e for e in obs.dom_elements if e.id == action.element_id), None)
            if not target:
                return f"error: element {action.element_id} not found"
            tab = self._tabs[self._active_idx]
            if target.element_kind == "variant_color":
                tab["selected_color"] = target.text
            elif target.element_kind == "variant_size":
                tab["selected_size"] = target.text
            elif target.element_kind == "size_chart":
                tab["size_chart_open"] = True
            return f"clicked [{target.id}] {target.text}"

        if action.action_type == "scroll":
            self._tabs[self._active_idx]["scrolled"] = True
            return f"scrolled {action.direction} {action.pixels}px"

        return f"executed {action.action_type}"
