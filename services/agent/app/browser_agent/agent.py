from __future__ import annotations

import base64
import hashlib
import logging
import time
from datetime import UTC, datetime
from urllib.parse import urlparse

from app.browser_agent.controller import BrowserBackend, PlaywrightVisualBackend
from app.browser_agent.schemas import (
    BrowserStepTrace,
    DOMElement,
    ExtractedTabProduct,
    VisualAction,
    VisualBrowseRequest,
    VisualBrowseResponse,
    VisualObservation,
)
from app.connectors.normalizers import infer_category, infer_color, normalize_color
from app.harness.store import HarnessStore
from app.providers.database import CatalogRepository, normalize_vi
from app.providers.llm import LLMProvider
from app.schemas.product import Product, ProductSource

logger = logging.getLogger(__name__)

# Color synonym matching for clicking Vietnamese/English swatches in the browser
_SWATCH_SYNONYMS: dict[str, tuple[str, ...]] = {
    "black": ("den", "black"),
    "white": ("trang", "white"),
    "olive": ("reu", "olive"),
    "gray": ("xam", "ghi", "gray", "grey"),
    "beige": ("be", "kem", "beige", "cream"),
    "navy": ("navy", "xanh than"),
    "blue": ("xanh", "blue"),
    "brown": ("nau", "brown"),
    "red": ("do", "red"),
    "pink": ("hong", "pink"),
}


def _matches_color(element_text: str, target_color: str | None) -> bool:
    if not target_color:
        return False
    canonical = normalize_color(target_color) or normalize_vi(target_color)
    syns = _SWATCH_SYNONYMS.get(canonical, (canonical,))
    norm_el = normalize_vi(element_text)
    return any(s in norm_el for s in syns)


def _format_vnd(price: int) -> str:
    return f"{price:,}đ".replace(",", ".")


class VisualBrowserAgent:
    """
    Full Visual Computer/Browser Agent:
    - Observes BOTH viewport screenshots (PNG) and compact numbered interactive DOM elements.
    - Interacts across multiple steps: navigates target pages, selects color/size variants, opens
      size chart modals, opens multiple tabs to compare prices across marketplaces/local brands.
    - Powered by Harness² active prompt + domain skills and 3-mode LLMProvider
      (`full_local` Ollama multimodal | `hybrid` | `full_cloud` Gemini), with deterministic
      DOM-policy fallback when no model server is reachable.
    - Stops cleanly if CAPTCHA / login gate is detected (never bypasses anti-bot checks).
    """

    def __init__(
        self,
        llm: LLMProvider,
        harness_store: HarnessStore,
        repo: CatalogRepository | None = None,
        llm_mode: str = "full_cloud",
        timeout_ms: int = 20_000,
    ):
        self._llm = llm
        self._harness_store = harness_store
        self._repo = repo
        self._llm_mode = llm_mode
        self._timeout_ms = timeout_ms

    def _deterministic_policy(
        self,
        obs: VisualObservation,
        req: VisualBrowseRequest,
        pending_urls: list[str],
        extracted_tabs: set[int],
    ) -> VisualAction:
        """Deterministic visual/DOM state machine (used when Ollama/Gemini isn't active)."""
        # 1. Navigate to first URL if still on blank tab
        if (not obs.url or obs.url == "about:blank") and pending_urls:
            return VisualAction(
                action_type="navigate",
                url=pending_urls[0],
                reasoning="Open first candidate storefront URL",
            )

        # 2. On an active un-extracted product tab: select color -> select size -> open size chart -> extract
        if obs.active_tab not in extracted_tabs and obs.url and obs.url != "about:blank":
            if req.target_color and not _matches_color(obs.selected_color or "", req.target_color):
                color_el = next(
                    (
                        el
                        for el in obs.dom_elements
                        if el.element_kind == "variant_color" and _matches_color(el.text, req.target_color)
                    ),
                    None,
                )
                if color_el is not None:
                    return VisualAction(
                        action_type="click",
                        element_id=color_el.id,
                        reasoning=f"Select requested color swatch '{color_el.text}'",
                    )

            if req.target_size and (obs.selected_size or "").upper() != req.target_size.upper():
                size_el = next(
                    (
                        el
                        for el in obs.dom_elements
                        if el.element_kind == "variant_size" and el.text.strip().upper() == req.target_size.upper()
                    ),
                    None,
                )
                if size_el is not None:
                    return VisualAction(
                        action_type="click",
                        element_id=size_el.id,
                        reasoning=f"Select requested size chip '{size_el.text}'",
                    )

            if not obs.detected_size_chart:
                sc_el = next(
                    (el for el in obs.dom_elements if el.element_kind == "size_chart" and not el.is_selected),
                    None,
                )
                if sc_el is not None:
                    return VisualAction(
                        action_type="click",
                        element_id=sc_el.id,
                        reasoning="Open size chart modal/table before extracting product",
                    )

            return VisualAction(
                action_type="extract_product",
                reasoning="Verified title, price, variants, and size chart on active tab",
            )

        # 3. Open next comparison URL in a new tab if compare_multi_tab is enabled
        if req.compare_multi_tab and pending_urls:
            return VisualAction(
                action_type="open_tab",
                url=pending_urls[0],
                reasoning="Open comparison storefront in a new tab",
            )

        return VisualAction(
            action_type="finish",
            reasoning="Completed visual extraction and multi-tab comparison",
        )

    async def _decide_next_action(
        self,
        obs: VisualObservation,
        req: VisualBrowseRequest,
        pending_urls: list[str],
        extracted_tabs: set[int],
        system_prompt: str,
        step_idx: int,
    ) -> VisualAction:
        # Always navigate immediately if tab is blank
        if (not obs.url or obs.url == "about:blank") and pending_urls:
            return VisualAction(
                action_type="navigate",
                url=pending_urls[0],
                reasoning="Navigate to initial target storefront",
            )

        dom_lines = [
            f"[{el.id}] <{el.tag}> ({el.element_kind}{', SELECTED' if el.is_selected else ''}): {el.text or el.placeholder or el.href}"
            for el in obs.dom_elements[:40]
        ]
        prompt = (
            f"Step {step_idx + 1}/{req.max_steps} | Shopping query: {req.query}\n"
            f"Target color: {req.target_color or 'any'} | Target size: {req.target_size or 'any'} | "
            f"Price max: {req.price_max or 'none'} | Compare multi-tab: {req.compare_multi_tab}\n"
            f"Active Tab [{obs.active_tab}]: {obs.url} ({obs.title})\n"
            f"Already extracted tab indices: {sorted(extracted_tabs)}\n"
            f"Remaining comparison URLs to inspect via open_tab: {pending_urls}\n"
            f"Detected price: {obs.detected_price} | Selected color: {obs.selected_color} | "
            f"Selected size: {obs.selected_size} | Size chart rows: {len(obs.detected_size_chart)}\n"
            "Interactive DOM elements:\n" + ("\n".join(dom_lines) or "(none)")
        )

        images: list[bytes] = []
        if obs.screenshot_png_b64:
            try:
                images.append(base64.b64decode(obs.screenshot_png_b64))
            except Exception:
                pass

        if images:
            llm_action, _ = await self._llm.generate_vision_structured(
                prompt=prompt,
                images=images,
                response_model=VisualAction,
                system_instruction=system_prompt,
                temperature=0.1,
            )
            if llm_action is not None:
                return llm_action

        return self._deterministic_policy(obs, req, pending_urls, extracted_tabs)

    @staticmethod
    def _build_extracted_product(obs: VisualObservation) -> ExtractedTabProduct:
        domain = urlparse(obs.url).netloc.replace("www.", "") or "unknown"
        ld = obs.json_ld_product or {}
        title = str(ld.get("name") or obs.title or "Sản phẩm thời trang").strip()
        brand_raw = ld.get("brand")
        brand = brand_raw.get("name") if isinstance(brand_raw, dict) else brand_raw
        avail_colors = [el.text for el in obs.dom_elements if el.element_kind == "variant_color"]
        avail_sizes = [el.text for el in obs.dom_elements if el.element_kind == "variant_size"]
        return ExtractedTabProduct(
            tab_index=obs.active_tab,
            url=obs.url,
            source_domain=domain,
            title=title,
            brand=str(brand).strip() if brand else None,
            category=infer_category(title),
            price=obs.detected_price or 0,
            original_price=obs.detected_original_price,
            selected_color=obs.selected_color or infer_color(title),
            selected_size=obs.selected_size,
            available_colors=avail_colors,
            available_sizes=avail_sizes,
            size_chart=obs.detected_size_chart,
            images=obs.detected_images[:5],
            shop_name=f"{brand} ({domain})" if brand else domain,
        )

    async def _maybe_save_to_catalog(self, item: ExtractedTabProduct) -> str | None:
        if self._repo is None or item.price <= 0:
            return None
        source = ProductSource.TIKI if "tiki.vn" in item.source_domain else ProductSource.LOCAL_BRAND
        ext_id = f"visual-{hashlib.sha1(item.url.encode('utf-8')).hexdigest()[:10]}"
        prod = Product(
            id=f"{source.value}:{ext_id}",
            source=source,
            external_id=ext_id,
            title=item.title,
            brand=item.brand,
            category=item.category,
            attributes={
                "color": normalize_color(item.selected_color) or infer_color(item.title),
                "sizes": item.available_sizes,
                "size_chart": [r.model_dump() for r in item.size_chart],
                "extraction_engine": "visual_browser_agent",
            },
            price=item.price,
            original_price=item.original_price,
            shop_name=item.shop_name or item.source_domain,
            shop_badge="Verified via Visual Browser",
            url=item.url,
            images=item.images,
            fetched_at=datetime.now(UTC),
        )
        await self._repo.upsert_products([prod])
        return prod.id

    async def run(
        self,
        req: VisualBrowseRequest,
        *,
        backend: BrowserBackend | None = None,
        runtime_prompt_override: str | None = None,
    ) -> VisualBrowseResponse:
        t0 = time.perf_counter()
        urls = list(dict.fromkeys(u.strip() for u in req.start_urls if u and u.strip()))
        domains = [urlparse(u).netloc.replace("www.", "") for u in urls]

        if runtime_prompt_override is not None:
            system_prompt = runtime_prompt_override
            skills_used = ["harness2-probe"]
        elif req.use_harness2:
            system_prompt, skills_used = self._harness_store.build_runtime_prompt(domains=domains)
        else:
            system_prompt = "You are a visual shopping browser agent. Verify prices and variants accurately."
            skills_used = []

        owns_backend = backend is None
        browser = backend or PlaywrightVisualBackend(timeout_ms=self._timeout_ms)
        pending_urls = list(urls)
        extracted_tabs: set[int] = set()
        extracted_products: list[ExtractedTabProduct] = []
        steps: list[BrowserStepTrace] = []
        last_tabs = []
        status = "completed"
        blocked_reason: str | None = None

        await browser.start(headless=req.headless)
        try:
            for step_idx in range(req.max_steps):
                obs = await browser.observe()
                last_tabs = obs.tabs

                if obs.captcha_or_login_detected:
                    status = "captcha_or_login_blocked"
                    blocked_reason = obs.blocked_reason or "CAPTCHA/login wall detected; stopped cleanly."
                    break

                action = await self._decide_next_action(
                    obs=obs,
                    req=req,
                    pending_urls=pending_urls,
                    extracted_tabs=extracted_tabs,
                    system_prompt=system_prompt,
                    step_idx=step_idx,
                )

                if action.action_type == "finish":
                    steps.append(
                        BrowserStepTrace(
                            step=step_idx + 1,
                            tab_index=obs.active_tab,
                            url=obs.url,
                            action=action,
                            result="finished",
                            had_screenshot=bool(obs.screenshot_png_b64),
                        )
                    )
                    break

                if action.action_type == "extract_product":
                    item = self._build_extracted_product(obs)
                    if req.save_to_catalog:
                        item.saved_product_id = await self._maybe_save_to_catalog(item)
                    extracted_products.append(item)
                    extracted_tabs.add(obs.active_tab)
                    steps.append(
                        BrowserStepTrace(
                            step=step_idx + 1,
                            tab_index=obs.active_tab,
                            url=obs.url,
                            action=action,
                            result=f"extracted '{item.title}' ({_format_vnd(item.price)}, color={item.selected_color}, size={item.selected_size})",
                            had_screenshot=bool(obs.screenshot_png_b64),
                        )
                    )
                    continue

                if action.action_type in {"navigate", "open_tab"} and action.url in pending_urls:
                    pending_urls.remove(action.url)

                outcome = await browser.execute_action(action)
                steps.append(
                    BrowserStepTrace(
                        step=step_idx + 1,
                        tab_index=obs.active_tab,
                        url=obs.url,
                        action=action,
                        result=outcome,
                        had_screenshot=bool(obs.screenshot_png_b64),
                    )
                )
        finally:
            if owns_backend:
                await browser.close()
            else:
                await browser.close()

        priced = sorted((p for p in extracted_products if p.price > 0), key=lambda p: p.price)
        best_summary: str | None = None
        if len(priced) >= 2:
            top_parts = [f"{_format_vnd(p.price)} tại {p.source_domain}" for p in priced[:3]]
            best_summary = f"So sánh {len(priced)} tab: Rẻ nhất {' · '.join(top_parts)}"
        elif len(priced) == 1:
            p0 = priced[0]
            best_summary = f"Đã xác minh trên {p0.source_domain}: {_format_vnd(p0.price)}"
        elif status == "completed" and not extracted_products:
            status = "partial"

        return VisualBrowseResponse(
            status=status,  # type: ignore[arg-type]
            query=req.query,
            products=extracted_products,
            best_price_summary=best_summary,
            tabs_visited=last_tabs,
            steps=steps,
            harness_skills_used=skills_used,
            blocked_reason=blocked_reason,
            latency_ms=int((time.perf_counter() - t0) * 1000),
            llm_mode=self._llm_mode,
        )


__all__ = ["DOMElement", "VisualBrowserAgent"]
