from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.base import BaseConnector
from app.connectors.gemini_db import GeminiDatabaseConnector, is_placeholder_product, is_unrequested_intimate_or_swim
from app.connectors.gemini_web_search import GeminiWebSearchConnector
from app.connectors.marketplace_search import MarketplacePublicSearchConnector
from app.connectors.normalizers import infer_gender, normalize_product_images
from app.connectors.shopify_haravan import ShopifyHaravanConnector
from app.connectors.shopify_storefront import ShopifyStorefrontSearchConnector
from app.connectors.tiki import TikiPublicConnector
from app.pipeline.cross_platform_eval import evaluate_cross_platform_offers
from app.pipeline.intent_parser import IntentParser, apply_profile_defaults
from app.pipeline.outfit_tools import OutfitToolsService, complementary_slots_for
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine, build_why_recommended, cover_product_sources, dedupe_ranked_cards
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.database import CatalogRepository, normalize_vi
from app.providers.llm import (
    EmbeddingOverrideProvider,
    FallbackCloudLLMRouter,
    GeminiProvider,
    HybridLLMRouter,
    LLMProvider,
    MultiProviderLLMRouter,
    TokenUsage,
)
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.outfit import ComposeOutfitsRequest, FindAlternativesRequest, OutfitItemSpec
from app.schemas.product import Product, ProductCard, ProductSource

logger = logging.getLogger(__name__)

_VI_DIACRITIC_RE = re.compile(r"[àáảãạăắằẳẵặâấầẩẫậđèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵ]", re.IGNORECASE)

TurnMode = Literal["conversational", "query_only", "query_and_interact"]

INTERACTIVE_TOOLS: frozenset[str] = frozenset(
    {
        "compose_outfit",
        "save_products_to_db",
        "update_db_product",
        "trigger_web_action",
    }
)

_INTERACT_ACTION_RE = re.compile(
    r"https?://|\b(?:"
    r"phoi\s+do|phoi\s+set|phoi\s+bo|phoi\s+(?:\w+\s+){0,3}voi|len\s+do|len\s+set|mix\s+do|mix\s+match|"
    r"mac\s+(?:cung|voi)\s+gi|ket\s+hop\s+voi|"
    r"(?:lam|tao|goi\s+y|len)\s+(?:cho\s+\w+\s+)?(?:giup\s+\w+\s+)?(?:\d+\s+)?(?:bo\s+|set\s+)?(?:outfit|bo\s+do|set\s+do)|"
    r"style\s+(?:this|it|them|these|that|the\b|me\b)|how\s+to\s+style|"
    r"(?:make|build|create|put\s+together|suggest|give\s+me)\s+(?:me\s+)?(?:an?\s+|some\s+|\d+\s+)?outfits?|"
    r"outfits?\s+(?:with|for|around|ideas?|from)|what\s+(?:to|should\s+i|can\s+i)\s+wear\s+with|"
    r"mo\s+(?:style\s+)?studio|sang\s+studio|open\s+(?:style\s+)?studio|style\s+studio|"
    r"mo\s+trang\s+tim\s+kiem|open\s+search|"
    r"luu\s+(?:bo|outfit|set|san\s+pham|vao\s+kho|vao\s+db|ho\s+so|chieu\s+cao|can\s+nang|size)|"
    r"save\s+(?:this|the|my|to\s+db|outfit|profile|it)|"
    r"cap\s+nhat|sua\s+thong\s+tin|doi\s+ho\s+so|update\s+(?:db|product|profile)|set\s+(?:my\s+)?profile|"
    r"bat\s+chip|loc\s+chip|apply\s+chip"
    r")\b",
    re.IGNORECASE,
)


_PREV_PRODUCTS_FOLLOWUP_RE = re.compile(
    r"\b(?:"
    r"reviews?|ratings?|stars?|feedback|comments?|pros|cons|quality|legit|worth\s+it|"
    r"compare|comparison|which\s+(?:one|is\s+best|is\s+better|should\s+i)|best\s+one|cheapest\s+one|"
    r"danh\s+gia|binh\s+luan|(?:may|bao\s+nhieu|so|diem)\s+sao|\d+(?:[.,]\d+)?\s*sao|"
    r"chat\s+luong|co\s+tot\s+khong|co\s+nen\s+mua|so\s+sanh|"
    r"(?:cai|mon|mau)\s+nao\s+(?:tot|on|ok|oke|okay|duoc|re|dep|dang\s+mua)"
    r")\b",
    re.IGNORECASE,
)


def is_previous_products_followup(
    message: str,
    preview: ParsedIntent,
    *,
    has_previous_products: bool = False,
) -> bool:
    """
    Detect follow-up evaluation/review/comparison questions referring to previously shown products
    (e.g. 'reviews?', 'ratings?', 'which one is best?', 'đánh giá sao?', 'so sánh giá').
    """
    if not has_previous_products:
        return False
    if preview.category is not None or preview.brand is not None:
        return False
    norm = normalize_vi(message)
    return bool(_PREV_PRODUCTS_FOLLOWUP_RE.search(norm))


def classify_turn_mode(
    message: str,
    preview: ParsedIntent,
    *,
    has_previous_products: bool = False,
) -> TurnMode:
    """
    Differentiate cleanly between:
    - `conversational`: greeting / general chat / advice with no search or action intent
    - `query_only`: read-only live/DB product search, price/review/rating comparison, or catalog stats
    - `query_and_interact`: query + interactive web/DB actions (styling outfits, opening Studio/Search,
      saving outfits, updating profile/DB, or extracting a pasted URL)
    """
    norm = normalize_vi(message)
    if _INTERACT_ACTION_RE.search(norm):
        return "query_and_interact"
    if has_previous_products and re.search(r"\b(?:outfit|outfits|phoi|style|styling|mix|studio|luu|save)\b", norm):
        return "query_and_interact"
    if is_previous_products_followup(message, preview, has_previous_products=has_previous_products):
        return "query_only"
    if preview.is_conversational:
        return "conversational"
    return "query_only"


GEMINI_NATIVE_AGENT_PROMPT = """You are ViseShoper AI Fashion Agent — an autonomous Vietnamese/English shopping, review-evaluation & styling agent operating inside a live tool environment.

Every query is unique. NEVER assume fixed data or force irrelevant items to pass — evaluate real evidence from live platforms and DB connectors dynamically.

CRITICAL RULES:
1. Language: ALWAYS reply in the exact language the user writes in (natural Vietnamese for Vietnamese queries, English for English queries).
2. Conversational vs Shopping (`turn_mode`):
   - Inspect `[turn_mode=...]` in the context header.
   - If `turn_mode=conversational` (greetings, acknowledgements, venting, general styling Q&A without searching), reply directly with ZERO tool calls.
   - If `turn_mode=query_only`: ONLY use read-only search, comparison, review/rating evaluation, and DB inspection tools. NEVER mutate DB records or navigate the web UI.
   - If `turn_mode=query_and_interact`: you may BOTH query AND interact — compose outfits around previous items (`compose_outfit`), trigger web app functions (`trigger_web_action`: open Style Studio, open Search page, save outfit, update profile, apply chips), or save/update DB records.
3. Live Searches First + API Budget Awareness:
   - For shopping searches, call `search_live_platforms` FIRST so live multi-platform sources (Shopee, TikTok Shop, Lazada, Tiki, official stores — enhanced with Gemini Grounding) are queried across platforms together with the catalog.
   - The system tracks session & global API usage (`api_budget`). If `search_live_platforms` reports `mode=db_connectors` (session/global quota high or cooldown active), immediately rely on DB connectors (`search_catalog_db`, `query_db_structured`, `get_db_catalog_stats`) rather than retrying live web searches.
4. Cross-Platform Review, Rating & Relevance Evaluation:
   - Evaluate returned offers across DIFFERENT platforms (price differences, verified ratings, review counts, sold counts, and observed review highlights) using the evaluation data from `search_live_platforms` or `evaluate_offers_and_reviews`.
   - Check EVERY candidate title strictly against what the user actually asked. NEVER present off-topic items that only collided on one stray syllable (and NEVER include swimwear/bikini/underwear/kids' items unless explicitly requested).
   - If nothing genuinely matches the user's specific request, say so honestly instead of showing unrelated products, and offer clear next steps.
   - Before your final text reply when showing items, call `present_products(product_ids=[...])` with ONLY verified, genuinely relevant IDs (ordered across platforms when relevant).
5. Styling & Web Interaction (`turn_mode=query_and_interact`):
   - When asked to style a previously shown product or make an outfit, inspect `[Previously shown products]`, call `compose_outfit(anchor_product_id=..., occasion=..., gender=..., budget_max=...)`, call `present_products` with the anchor + complementary items, and explain why the pieces match.
   - When the user asks to open Style Studio, save an outfit, open filtered Search, update their profile, or apply ranking chips, call `trigger_web_action(...)` with verified parameters.
6. Grounding: NEVER invent prices, ratings, reviews, shops, or URLs. Every number or review highlight must come directly from tool observations.
7. Clarification: Only call `ask_clarification` for genuinely broad requests (e.g. "đồ đi tiệc") missing item type, gender, and budget — NEVER when styling or asking about reviews/ratings/comparisons of `[Previously shown products]`, and NEVER when searching a specific product/brand. When `[Previously shown products]` are present and the user asks "reviews?", "ratings?", "compare", or "which is best?", call `evaluate_offers_and_reviews` directly (and optionally `search_live_platforms` if ratings/reviews are missing) without asking clarifying questions.
8. Product references: "#N" / "cái thứ N" means item N of `[Previously shown products]`. If the user names a number that list does not have, or clearly means an earlier list, use the `[Sản phẩm đã hiện: ...]` lists in the conversation history (search that title if you need details). If it is still ambiguous, say which items you are comparing instead of guessing.
9. Answer the question asked: for questions about specs, battery, warranty, materials, or comparisons, reply in text with what the tool observations say (say plainly when a detail is not listed). Do not just announce "found N options".
10. Never show internal product IDs (like `shopee:serper-123...`) to the user; refer to items by their number and name.
"""

AGENT_STRUCTURED_PROMPT = """You are ViseShoper AI Fashion Agent — an autonomous shopping, review-evaluation & styling agent operating inside a tool environment.

At each step, inspect `[turn_mode=...]`, `[api_budget=...]`, conversation history, user message, and previous tool observations, then choose ONE action:
1. "call_tools": Invoke 1 to 3 allowed tools in parallel.
2. "clarify": Ask at most 1 concise clarifying question (with 3-4 quick_replies) ONLY for broad requests missing item type, gender & budget.
3. "finish": Reply directly to the user in their language, evaluating offers/reviews/ratings across platforms and selecting verified `selected_product_ids` to display as cards.

Read-only tools (allowed in `query_only` & `query_and_interact`):
- search_live_platforms(query, category?, gender?, color?, brand?, source?, price_min?, price_max?, limit?)  [LIVE FIRST across platforms; auto-switches to DB connectors when API budget is high]
- search_catalog_db(query, category?, gender?, color?, brand?, price_min?, price_max?, limit?)
- query_db_structured(category?, gender?, brand?, color?, source?, price_min?, price_max?, sort_by?, limit?)
- evaluate_offers_and_reviews(product_ids?)
- inspect_product(product_id)
- extract_product_url(url)
- get_db_catalog_stats(budget_max?)
- list_connector_status()

Interactive tools (ONLY allowed in `query_and_interact`):
- compose_outfit(anchor_product_id?, slots?, occasion?, gender?, budget_max?)
- trigger_web_action(web_action, product_id?, product_ids?, query?, occasion?, gender?, budget_max?, title?, chips?, profile_patch?)
- save_products_to_db(product_ids)
- update_db_product(product_id, ...)

RULES:
- Match the user's language (Vietnamese for Vietnamese, English for English).
- NEVER present unrelated products or invent prices/ratings/reviews/URLs. Evaluate cross-platform prices, ratings, and reviews from tool observations.
- On `query_only` turns, NEVER call interactive/mutating tools.
- Never show internal product IDs (like `shopee:serper-123...`) in `reply`; refer to items by their number and name.
"""


_SHOWN_PRODUCTS_MARKER = "[Sản phẩm đã hiện:"
_INTERNAL_ID_RE = re.compile(
    r"\s*\(?`?\b(?:shopee|lazada|tiki|tiktok|tiktok_shop|local_brand|shopify|woocommerce|sendo|web|serper)"
    r":[A-Za-z0-9_\-]{4,}`?\)?"
)


def _history_snippet(content: str, limit: int) -> str:
    """Trim a history message but keep the web's shown-products list, so ordinal follow-ups can be resolved."""
    idx = content.find(_SHOWN_PRODUCTS_MARKER)
    if idx < 0:
        return content[:limit]
    return (content[: min(idx, limit)].rstrip() + "\n" + content[idx : idx + 900]).strip()


def _response_text(response: Any) -> str:
    """Text of a Gemini response; reads text parts directly so a stray function-call part can't hide it."""
    try:
        text = str(getattr(response, "text", "") or "")
    except Exception:
        text = ""
    if not text:
        for cand in getattr(response, "candidates", None) or []:
            parts = getattr(getattr(cand, "content", None), "parts", None) or []
            text = "".join(str(getattr(p, "text", "") or "") for p in parts)
            if text:
                break
    return text.strip()


def strip_internal_product_ids(text: str) -> str:
    """Remove internal ids such as `lazada:serper-1148...` that the model sometimes echoes into its reply."""
    cleaned = _INTERNAL_ID_RE.sub("", text or "")
    return re.sub(r"[ \t]+([,.;:)])", r"\1", cleaned)


class ToolCallRequest(BaseModel):
    """Typed tool call schema (zero free-form dict[str, Any] so Gemini structured output always validates)."""

    tool: Literal[
        "search_live_platforms",
        "search_catalog_db",
        "query_db_structured",
        "evaluate_offers_and_reviews",
        "get_db_catalog_stats",
        "list_connector_status",
        "update_db_product",
        "search_live_web",
        "inspect_product",
        "extract_product_url",
        "compose_outfit",
        "save_products_to_db",
        "trigger_web_action",
    ]
    query: str | None = None
    category: str | None = None
    gender: str | None = None
    color: str | None = None
    brand: str | None = None
    source: str | None = None
    sort_by: str | None = None
    price_min: int | None = None
    price_max: int | None = None
    price: int | None = None
    material: str | None = None
    style: str | None = None
    fit: str | None = None
    limit: int | None = None
    product_id: str | None = None
    anchor_product_id: str | None = None
    product_ids: list[str] = Field(default_factory=list)
    url: str | None = None
    slots: list[str] = Field(default_factory=list)
    occasion: str | None = None
    budget_max: int | None = None
    web_action: str | None = None
    title: str | None = None
    chips: list[str] = Field(default_factory=list)
    size: str | None = None
    height_cm: int | None = None
    weight_kg: int | None = None

    @model_validator(mode="before")
    @classmethod
    def _coerce_llm_json(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        # Flatten nested {"arguments": {...}} or {"args": {...}} commonly returned by OpenAI-compatible models
        for nested_key in ("arguments", "args", "parameters"):
            nested = out.pop(nested_key, None)
            if isinstance(nested, dict):
                for k, v in nested.items():
                    if k not in out or out[k] is None:
                        out[k] = v
        if isinstance(out.get("tool"), str):
            out["tool"] = out["tool"].strip()
        elif isinstance(out.get("name"), str) and not out.get("tool"):
            out["tool"] = out.pop("name").strip()
        for list_field in ("product_ids", "slots", "chips"):
            if out.get(list_field) is None:
                out[list_field] = []
        return out

    def to_arguments(self) -> dict[str, Any]:
        args: dict[str, Any] = {}
        for key in (
            "query",
            "category",
            "gender",
            "color",
            "brand",
            "source",
            "sort_by",
            "price_min",
            "price_max",
            "price",
            "material",
            "style",
            "fit",
            "limit",
            "product_id",
            "anchor_product_id",
            "url",
            "occasion",
            "budget_max",
            "web_action",
            "title",
            "size",
            "height_cm",
            "weight_kg",
        ):
            val = getattr(self, key)
            if val is not None:
                args[key] = val
        if self.product_ids:
            args["product_ids"] = list(self.product_ids)
        if self.slots:
            args["slots"] = list(self.slots)
        if self.chips:
            args["chips"] = list(self.chips)
        return args


class AgentDecision(BaseModel):
    thought: str = Field(default="", description="Brief internal reasoning on the next action")
    action: Literal["call_tools", "clarify", "finish"]
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    reply: str = Field(default="", description="Natural response in the user's language when action='finish'")
    selected_product_ids: list[str] = Field(
        default_factory=list,
        description="Verified product IDs from tool observations to display as UI cards",
    )
    clarify: ClarifyQuestion | None = None
    detected_locale: Literal["vi", "en"] = "vi"

    @model_validator(mode="before")
    @classmethod
    def _coerce_llm_json(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        raw_action = str(out.get("action") or "finish").strip().lower()
        if raw_action in {"call_tool", "tool_call", "tool_calls", "tools", "use_tools"}:
            out["action"] = "call_tools"
        elif raw_action in {"reply", "respond", "answer", "final", "done"}:
            out["action"] = "finish"
        elif raw_action in {"ask", "clarification"}:
            out["action"] = "clarify"
        if out.get("thought") is None:
            out["thought"] = ""
        if out.get("reply") is None:
            out["reply"] = ""
        if out.get("tool_calls") is None:
            out["tool_calls"] = []
        if out.get("selected_product_ids") is None:
            out["selected_product_ids"] = []
        raw_loc = str(out.get("detected_locale") or "vi").strip().lower()
        out["detected_locale"] = "en" if raw_loc.startswith("en") else "vi"
        return out


@dataclass
class AgentTraceStep:
    step: int
    tool: str
    arguments: dict[str, Any]
    observation: str
    result_count: int = 0
    latency_ms: int = 0
    error: str | None = None


@dataclass
class AgentEnvironment:
    """Per-turn stateful workspace where the LLM collects verified products and tool observations."""

    request: ChatStreamRequest
    search_intent: ParsedIntent | None = None
    turn_mode: TurnMode = "query_only"
    session_key: str = "anon"
    api_budget_mode: str = "live_first"
    api_budget_reason: str = "live_first"
    collected_products: dict[str, Product] = field(default_factory=dict)
    search_matches: dict[str, Product] = field(default_factory=dict)
    selected_product_ids: list[str] = field(default_factory=list)
    composed_outfit_ids: list[str] = field(default_factory=list)
    discovered_web_products: list[Product] = field(default_factory=list)
    web_actions: list[dict[str, Any]] = field(default_factory=list)
    connector_stats: list[dict[str, Any]] = field(default_factory=list)
    failed_sources: list[str] = field(default_factory=list)
    trace: list[AgentTraceStep] = field(default_factory=list)
    clarify_request: ClarifyQuestion | None = None
    total_usage: TokenUsage = field(default_factory=lambda: TokenUsage(model="agent"))

    def register_products(self, products: list[Product], *, from_web: bool = False) -> None:
        for p in products:
            existing = self.collected_products.get(p.id)
            if existing is None or (p.semantic_score or 0.0) > (existing.semantic_score or 0.0):
                self.collected_products[p.id] = p
            if from_web and all(wp.id != p.id for wp in self.discovered_web_products):
                self.discovered_web_products.append(p)

    def add_usage(self, usage: TokenUsage) -> None:
        self.total_usage.input_tokens += usage.input_tokens
        self.total_usage.output_tokens += usage.output_tokens
        if usage.model and usage.model != "local-heuristic":
            self.total_usage.model = usage.model


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _detect_locale(text: str, default_locale: str = "vi") -> str:
    if _VI_DIACRITIC_RE.search(text):
        return "vi"
    return "en" if default_locale == "en" else "vi"


def _resolve_gemini_provider(llm: LLMProvider) -> GeminiProvider | None:
    """Extract the underlying GeminiProvider when running on Gemini API (even behind routers/wrappers)."""
    if isinstance(llm, GeminiProvider):
        return llm
    if isinstance(llm, EmbeddingOverrideProvider):
        return _resolve_gemini_provider(llm.chat)
    if isinstance(llm, MultiProviderLLMRouter):
        for p in llm.providers:
            found = _resolve_gemini_provider(p)
            if found is not None:
                return found
        return None
    if isinstance(llm, FallbackCloudLLMRouter):
        return _resolve_gemini_provider(llm.primary) or _resolve_gemini_provider(llm.fallback)
    if isinstance(llm, HybridLLMRouter) and llm.cloud is not None:
        return _resolve_gemini_provider(llm.cloud)
    return None


def _resolve_non_gemini_cloud_llms(llm: LLMProvider) -> list[LLMProvider]:
    """Extract ALL surviving non-Gemini cloud LLMs (OpenAI, Groq, Cerebras, OpenRouter, Mistral, etc.) in rotation order."""
    if isinstance(llm, GeminiProvider) or llm.name == "local-heuristic":
        return []
    if isinstance(llm, EmbeddingOverrideProvider):
        return _resolve_non_gemini_cloud_llms(llm.chat)
    if isinstance(llm, MultiProviderLLMRouter):
        out: list[LLMProvider] = []
        for p in llm.providers:
            out.extend(_resolve_non_gemini_cloud_llms(p))
        return out
    if isinstance(llm, FallbackCloudLLMRouter):
        return _resolve_non_gemini_cloud_llms(llm.primary) + _resolve_non_gemini_cloud_llms(llm.fallback)
    if isinstance(llm, HybridLLMRouter) and llm.cloud is not None:
        return _resolve_non_gemini_cloud_llms(llm.cloud)
    return [llm]


def _resolve_non_gemini_cloud_llm(llm: LLMProvider) -> LLMProvider | None:
    llms = _resolve_non_gemini_cloud_llms(llm)
    return llms[0] if llms else None


def _build_gemini_tool_declarations(turn_mode: TurnMode = "query_and_interact") -> Any:
    """Build native google-genai FunctionDeclaration Tool bundle filtered by turn_mode (query_only vs query_and_interact)."""
    from google.genai import types

    def _s(desc: str) -> Any:
        return types.Schema(type=types.Type.STRING, description=desc)

    def _i(desc: str) -> Any:
        return types.Schema(type=types.Type.INTEGER, description=desc)

    def _arr_s(desc: str) -> Any:
        return types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(type=types.Type.STRING),
            description=desc,
        )

    declarations = [
        types.FunctionDeclaration(
            name="search_live_platforms",
            description=(
                "PRIMARY shopping search tool: searches LIVE across platforms (Shopee, TikTok Shop, Lazada, Tiki, "
                "and official brand stores — enhanced with Gemini Grounding) alongside the catalog, and evaluates "
                "ratings, reviews, and prices across platforms. Automatically switches to DB connectors when "
                "session/global API usage is high."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": _s("Natural Vietnamese/English product query"),
                    "category": _s("Optional category: tops, bottoms, outerwear, dresses, shoes, bags, accessories"),
                    "gender": _s("Optional gender: male, female, unisex"),
                    "color": _s("Optional canonical English color"),
                    "brand": _s("Optional brand name"),
                    "source": _s("Optional single platform focus: shopee, tiktok_shop, lazada, tiki, local_brand"),
                    "price_min": _i("Optional minimum price in VND"),
                    "price_max": _i("Optional maximum price in VND"),
                    "limit": _i("Max items to return (5 to 25)"),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="search_catalog_db",
            description=(
                "Query the indexed fashion database (Supabase/SQLite) directly via DB connectors without using live "
                "web search quota. Use when API budget switched to db_connectors or for fast catalog lookups."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": _s("Natural Vietnamese/English search query for the database"),
                    "category": _s("Optional category: tops, bottoms, outerwear, dresses, shoes, bags, accessories"),
                    "gender": _s("Optional gender: male, female, unisex"),
                    "color": _s("Optional canonical color in English (black, white, olive, beige, navy, etc.)"),
                    "brand": _s("Optional brand name"),
                    "price_min": _i("Optional minimum price in VND"),
                    "price_max": _i("Optional maximum price in VND"),
                    "limit": _i("Max items to return (5 to 30)"),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="evaluate_offers_and_reviews",
            description=(
                "Evaluate collected products across platforms: compare prices & savings across Shopee/TikTok/Lazada/Tiki/Local Brands, "
                "compute Bayesian rating rankings, review/sales volume, and summarize observed review highlights."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "product_ids": _arr_s(
                        "Optional subset of verified product IDs to evaluate (defaults to all collected)"
                    ),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="list_connector_status",
            description=(
                "Inspect all registered DB and live platform connectors, their enabled state, cooldowns, "
                "and the current session/global API budget mode (live_first vs db_connectors)."
            ),
            parameters=types.Schema(type=types.Type.OBJECT, properties={}),
        ),
        types.FunctionDeclaration(
            name="search_live_web",
            description=(
                "Search real Vietnamese & global fashion stores directly on the live web, including non-affiliate "
                "Shopee Vietnam, TikTok Shop Vietnam, Tiki, and Google Search grounding. "
                "Call this whenever search_catalog_db returns fewer than 3 relevant matches, misses part of a set, "
                "or the user asks for Shopee / TikTok Shop listings."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": _s("Specific fashion product search query"),
                    "category": _s("Optional category: tops, bottoms, outerwear, dresses, shoes, bags, accessories"),
                    "gender": _s("Optional gender: male, female, unisex"),
                    "color": _s("Optional color"),
                    "brand": _s("Optional exact brand name requested by the user"),
                    "source": _s("Optional target marketplace: shopee, tiktok_shop, tiki, lazada, local_brand"),
                    "price_max": _i("Optional maximum budget in VND"),
                    "limit": _i("Max items to return (3 to 12)"),
                },
                required=["query"],
            ),
        ),
        types.FunctionDeclaration(
            name="inspect_product",
            description="Inspect full details (material, color, style, sizes, rating, shop, URL) of a product by ID.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"product_id": _s("Exact product ID from previous results")},
                required=["product_id"],
            ),
        ),
        types.FunctionDeclaration(
            name="extract_product_url",
            description="Extract live title, price, brand, and fashion attributes from a product URL pasted by the user.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"url": _s("Public HTTP(S) product URL")},
                required=["url"],
            ),
        ),
        types.FunctionDeclaration(
            name="compose_outfit",
            description=(
                "Compose complete, gender-coherent outfits from real catalog items. "
                "When styling a previously shown product, pass its exact id in `anchor_product_id` and complementary "
                "slots are chosen automatically (e.g. bottoms -> tops + shoes). Without an anchor, builds a full outfit."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "anchor_product_id": _s("Optional exact product ID from previous results to lock and style around"),
                    "slots": _arr_s(
                        "Optional complementary garment slots from: tops, bottoms, outerwear, dresses, shoes, bags"
                    ),
                    "occasion": _s("Occasion: casual, work, date, party, sport"),
                    "gender": _s("Optional gender: male, female, unisex"),
                    "budget_max": _i("Optional total budget in VND for the additional items"),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="query_db_structured",
            description=(
                "Directly query, filter, and sort the Supabase/SQLite products table by exact columns "
                "(category, gender, brand, color, source, price_min/price_max, sort_by). "
                "Use this for 'cheapest' (price_asc), 'most popular/worn' (sold_desc), 'top rated' (rating_desc), "
                "or strict gender filtering so men's and women's items are never mixed."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "category": _s("Optional category: tops, bottoms, outerwear, dresses, shoes, bags, accessories"),
                    "gender": _s("Optional strict gender filter: male, female, unisex"),
                    "brand": _s("Optional brand substring filter"),
                    "color": _s("Optional color filter"),
                    "source": _s("Optional source: tiki, local_brand, shopee, lazada, tiktok_shop"),
                    "price_min": _i("Optional minimum price in VND"),
                    "price_max": _i("Optional maximum price in VND"),
                    "sort_by": _s("Sort order: price_asc, price_desc, sold_desc, rating_desc, newest"),
                    "limit": _i("Max rows to return (5 to 30)"),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="get_db_catalog_stats",
            description=(
                "Inspect live database inventory statistics: total product count, counts and min/max prices "
                "per category, breakdown by source, top brands, and optional count within a budget."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "budget_max": _i("Optional budget ceiling in VND to count matching items"),
                },
            ),
        ),
        types.FunctionDeclaration(
            name="update_db_product",
            description="Update/fix metadata or fashion attributes (gender, color, material, style, fit, category, price) on an existing DB product.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "product_id": _s("Exact product ID to update"),
                    "category": _s("Optional corrected category"),
                    "brand": _s("Optional corrected brand"),
                    "price": _i("Optional updated price in VND"),
                    "gender": _s("Optional gender attribute: male, female, unisex"),
                    "color": _s("Optional canonical color attribute"),
                    "material": _s("Optional fabric/material attribute"),
                    "style": _s("Optional style: sporty, street, casual, smart_casual, formal"),
                    "fit": _s("Optional fit attribute"),
                },
                required=["product_id"],
            ),
        ),
        types.FunctionDeclaration(
            name="save_products_to_db",
            description="Embed and save newly discovered web product IDs into the catalog database.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"product_ids": _arr_s("List of verified product IDs to persist")},
                required=["product_ids"],
            ),
        ),
        types.FunctionDeclaration(
            name="present_products",
            description=(
                "Select the final ordered list of verified product IDs from tool observations to display as UI cards. "
                "Call this before writing your final reply whenever you want to show product cards."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "product_ids": _arr_s("Ordered list of verified product IDs to display to the user"),
                },
                required=["product_ids"],
            ),
        ),
        types.FunctionDeclaration(
            name="trigger_web_action",
            description=(
                "Interact with MoMo Web App functions (ONLY on query_and_interact turns): "
                "open_style_studio (seed & open /studio), open_search_page (open /search with filters), "
                "save_outfit (save composed outfit to Saved tab), update_profile (update user gender/size/height/weight/budget), "
                "or apply_chips (toggle cheapest/premium/top_rated/best_selling chips)."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "web_action": _s(
                        "One of: open_style_studio, open_search_page, save_outfit, update_profile, apply_chips"
                    ),
                    "product_id": _s("Optional verified product ID (e.g. for open_style_studio)"),
                    "product_ids": _arr_s("Optional list of verified product IDs (e.g. for save_outfit)"),
                    "query": _s("Optional search query (for open_search_page or open_style_studio)"),
                    "title": _s("Optional outfit title (for save_outfit)"),
                    "occasion": _s("Optional occasion: casual, work, date, party, sport"),
                    "gender": _s("Optional gender: male, female"),
                    "budget_max": _i("Optional budget ceiling in VND"),
                    "chips": _arr_s("Optional chips: cheapest, premium, top_rated, best_selling"),
                    "size": _s("Optional profile size: XS, S, M, L, XL, XXL"),
                    "height_cm": _i("Optional profile height in cm"),
                    "weight_kg": _i("Optional profile weight in kg"),
                },
                required=["web_action"],
            ),
        ),
        types.FunctionDeclaration(
            name="ask_clarification",
            description="Ask 1 concise clarifying question with quick-reply chips when a shopping request is too broad.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "question": _s("Concise clarifying question in the user's language"),
                    "reason": _s("Short reason key, e.g. missing_gender_and_budget"),
                    "quick_replies": _arr_s("3 to 4 short quick-reply options"),
                },
                required=["question", "quick_replies"],
            ),
        ),
    ]
    if turn_mode != "query_and_interact":
        declarations = [d for d in declarations if d.name not in INTERACTIVE_TOOLS]
    return types.Tool(function_declarations=declarations)


def _format_products_observation(products: list[Product], max_items: int = 12) -> str:
    if not products:
        return "0 matching products found."
    lines = [f"Found {len(products)} products (showing top {min(len(products), max_items)}):"]
    for p in products[:max_items]:
        color = p.attributes.get("color") or "-"
        gender = p.attributes.get("gender") or "-"
        rating_str = f"{p.rating:.1f}★({p.rating_count})" if p.rating else "no-rating"
        sold_str = f" | sold={p.sold_count:,}" if p.sold_count > 0 else ""
        raw_hl = p.attributes.get("review_highlights")
        hl_str = ""
        if isinstance(raw_hl, list):
            clean_hl = [str(x).strip() for x in raw_hl if str(x).strip()][:2]
            if clean_hl:
                hl_str = f" | reviews={' ; '.join(clean_hl)}"
        lines.append(
            f"- id={p.id} | cat={p.category} | {p.title} | {p.price:,}đ | "
            f"brand={p.brand or p.shop_name} | color={color} | gender={gender} | {rating_str}{sold_str} | src={p.source.value}{hl_str}"
        )
    return "\n".join(lines)


class MomoAgentRuntime:
    """
    Tool-calling agent environment for MOMO AI Agent.
    - Uses native Gemini API Function Calling (`google-genai` FunctionDeclaration + Part.from_function_response)
      whenever Gemini API is active.
    - Supports a typed structured-output ReAct loop for non-Gemini providers (OpenAI/Ollama/tests) and
      automatic failover when Gemini hits HTTP 429 rate limits.
    """

    def __init__(
        self,
        llm: LLMProvider,
        repo: CatalogRepository,
        ranking_engine: RankingEngine,
        observability: ObservabilityService,
        gemini_db: GeminiDatabaseConnector | None = None,
        gemini_web: GeminiWebSearchConnector | None = None,
        tiki_live: TikiPublicConnector | None = None,
        extractor: AgenticWebExtractor | None = None,
        outfit_tools: OutfitToolsService | None = None,
        gemini_provider: GeminiProvider | None = None,
        thinking_level: str = "low",
        enabled: bool = True,
        max_steps: int = 4,
        total_timeout_seconds: float = 22.0,
        intent_parser: IntentParser | None = None,
        brand_shops: ShopifyHaravanConnector | None = None,
        shopify_storefront: ShopifyStorefrontSearchConnector | None = None,
        marketplace_search: MarketplacePublicSearchConnector | None = None,
        search_engine: ParallelSearchEngine | None = None,
        api_budget: ApiBudgetGovernor | None = None,
        all_connectors: list[BaseConnector] | None = None,
    ):
        self._llm = llm
        self._gemini_provider = gemini_provider or _resolve_gemini_provider(llm)
        self._thinking_level = (thinking_level or "low").strip().lower()
        self._repo = repo
        self._ranking = ranking_engine
        self._obs = observability
        self._gemini_db = gemini_db
        self._gemini_web = gemini_web
        self._tiki_live = tiki_live
        self._extractor = extractor
        self._outfit_tools = outfit_tools
        self._intent_parser = intent_parser or IntentParser(llm)
        self._brand_shops = brand_shops
        self._shopify_storefront = shopify_storefront
        self._marketplace_search = marketplace_search
        self._search_engine = search_engine
        self._api_budget = api_budget
        self._all_connectors = list(all_connectors or [])
        self._enabled = enabled
        self._max_steps = max(1, min(max_steps, 6))
        self._total_timeout = total_timeout_seconds
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._failover_cursor: int = 0

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and (self._gemini_provider is not None or self._llm.name != "local-heuristic"))

    @property
    def uses_native_gemini_fc(self) -> bool:
        return self._gemini_provider is not None

    def _tool_status_label(self, tool_name: str, locale: str) -> str:
        vi_map = {
            "search_live_platforms": "Đang tìm kiếm trực tiếp đa sàn & đánh giá sản phẩm...",
            "search_catalog_db": "Đang tra cứu kho sản phẩm trong database...",
            "search_live_web": "Đang tìm kiếm trực tiếp trên web...",
            "evaluate_offers_and_reviews": "Đang so sánh giá, đánh giá & review giữa các sàn...",
            "list_connector_status": "Đang kiểm tra trạng thái các nguồn dữ liệu & hạn mức API...",
            "inspect_product": "Đang kiểm tra chi tiết sản phẩm...",
            "extract_product_url": "Đang đọc thông tin từ đường link sản phẩm...",
            "compose_outfit": "Đang phối bộ trang phục phù hợp...",
            "query_db_structured": "Đang lọc và sắp xếp trực tiếp trên database...",
            "get_db_catalog_stats": "Đang kiểm tra thống kê kho sản phẩm trong database...",
            "update_db_product": "Đang cập nhật thuộc tính sản phẩm trên database...",
            "save_products_to_db": "Đang lưu sản phẩm mới vào database...",
            "trigger_web_action": "Đang kết nối chức năng ứng dụng web...",
            "present_products": "Đang chọn lọc các sản phẩm phù hợp nhất...",
            "ask_clarification": "Đang chuẩn bị câu hỏi làm rõ...",
        }
        en_map = {
            "search_live_platforms": "Searching live platforms & evaluating offers...",
            "search_catalog_db": "Searching product database...",
            "query_db_structured": "Filtering and sorting database records...",
            "evaluate_offers_and_reviews": "Evaluating ratings, reviews & prices across platforms...",
            "list_connector_status": "Checking connector status & API budget...",
            "get_db_catalog_stats": "Checking live database inventory stats...",
            "update_db_product": "Updating product metadata in database...",
            "search_live_web": "Searching live web stores...",
            "inspect_product": "Inspecting product details...",
            "extract_product_url": "Extracting product details from URL...",
            "compose_outfit": "Composing outfit combinations...",
            "save_products_to_db": "Saving discovered products to database...",
            "trigger_web_action": "Connecting to web app action...",
            "present_products": "Selecting the best matching products...",
            "ask_clarification": "Preparing a clarifying question...",
        }
        return (en_map if locale == "en" else vi_map).get(tool_name, "Processing...")

    async def _execute_tool(
        self,
        env: AgentEnvironment,
        tool_name: str,
        args: dict[str, Any],
        step_num: int,
    ) -> AgentTraceStep:
        t0 = time.perf_counter()
        req = env.request
        search_intent = env.search_intent or ParsedIntent(
            raw_query=req.message, price_min=req.price_min, price_max=req.price_max, include_sources=list(req.sources)
        )
        tool_brand = search_intent.brand or str(args.get("brand") or "").strip() or None

        try:
            if tool_name in INTERACTIVE_TOOLS and env.turn_mode != "query_and_interact":
                obs = (
                    f"Tool '{tool_name}' is an interactive/mutating action and is blocked on turn_mode='{env.turn_mode}'. "
                    "Use read-only query and evaluation tools unless the user explicitly asks to interact, "
                    "style/compose an outfit, open a web view, save, or modify data."
                )
                return AgentTraceStep(
                    step=step_num,
                    tool=tool_name,
                    arguments=args,
                    observation=obs,
                    result_count=0,
                    latency_ms=int((time.perf_counter() - t0) * 1000),
                    error="blocked_by_turn_mode",
                )

            if tool_name == "present_products":
                raw_ids = args.get("product_ids") or []
                valid_ids = [str(pid) for pid in raw_ids if str(pid) in env.collected_products]
                env.selected_product_ids = valid_ids
                obs = f"Selected {len(valid_ids)} verified product(s) to display: {valid_ids}."
                count = len(valid_ids)

            elif tool_name == "ask_clarification":
                question = str(args.get("question") or "").strip()
                quick_replies = [str(x) for x in (args.get("quick_replies") or []) if str(x).strip()][:4]
                reason = str(args.get("reason") or "needs_clarification").strip()
                if question:
                    env.clarify_request = ClarifyQuestion(
                        question=question,
                        reason=reason,
                        quick_replies=quick_replies,
                    )
                obs = "Clarification queued."
                count = 1 if env.clarify_request else 0

            elif tool_name == "search_live_platforms":
                query = str(args.get("query") or req.message).strip()
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                if category not in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}:
                    category = None
                arg_gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                eff_gender = arg_gender if arg_gender in {"male", "female", "unisex"} else search_intent.gender
                arg_source = str(args.get("source") or "").strip().lower()
                include_sources = list(search_intent.include_sources)
                if arg_source:
                    try:
                        parsed_src = ProductSource(arg_source)
                        if parsed_src not in include_sources:
                            include_sources.append(parsed_src)
                    except ValueError:
                        pass
                price_min = max(
                    (int(value) for value in (args.get("price_min"), search_intent.price_min) if value is not None),
                    default=None,
                )
                price_max = min(
                    (int(value) for value in (args.get("price_max"), search_intent.price_max) if value is not None),
                    default=None,
                )
                limit = min(max(int(args.get("limit") or 12), 5), 25)
                query_hint = self._intent_parser.parse_deterministic(query, locale=search_intent.locale)
                retrieval_intent = search_intent.model_copy(
                    update={
                        "raw_query": query,
                        "category": category or search_intent.category,
                        "keywords_vi": query_hint.keywords_vi or search_intent.keywords_vi,
                        "keywords_en": query_hint.keywords_en or search_intent.keywords_en,
                        "gender": eff_gender,
                        "color": args.get("color") or search_intent.color,
                        "brand": tool_brand,
                        "price_min": price_min,
                        "price_max": price_max,
                        "include_sources": include_sources,
                    }
                )
                ranked_cards: list[ProductCard] = []
                if self._search_engine is not None:
                    results = await self._search_engine.search(
                        retrieval_intent,
                        all_sources=True,
                        strategy="auto",
                        session_key=env.session_key,
                    )
                    env.api_budget_mode = results.strategy_used
                    env.api_budget_reason = results.budget_reason
                    env.connector_stats = list(results.connector_stats)
                    env.failed_sources.extend(results.failed_sources)
                    ranked_cards = self._ranking.rank(results.products, retrieval_intent)
                    by_id = {p.id: p for p in results.products}
                    top_cards = cover_product_sources(ranked_cards, limit)
                    raw_items = [by_id[c.id] for c in top_cards if c.id in by_id]
                else:
                    terms = [t for t in query.split() if len(t) >= 2]
                    if query and query not in terms:
                        terms.insert(0, query)
                    raw_items = await self._repo.search_products(
                        query_terms=terms,
                        category=retrieval_intent.category,
                        sources=include_sources or None,
                        exclude_sources=retrieval_intent.exclude_sources or None,
                        price_min=price_min,
                        price_max=price_max,
                        limit=limit,
                        brand=tool_brand,
                        gender=eff_gender,
                    )
                    ranked_cards = self._ranking.rank(raw_items, retrieval_intent)
                    by_id = {p.id: p for p in raw_items}
                env.search_matches.update((card.id, by_id[card.id]) for card in ranked_cards if card.id in by_id)
                items = [
                    p
                    for p in raw_items
                    if not (self._repo.name == "supabase" and is_placeholder_product(p))
                    and not is_unrequested_intimate_or_swim(p.title, req.message)
                ]
                live_items = [p for p in items if p.text_embedding is None and p.semantic_score is None]
                db_items = [p for p in items if p not in live_items]
                if db_items:
                    env.register_products(db_items, from_web=False)
                if live_items:
                    env.register_products(live_items, from_web=True)
                eval_report = evaluate_cross_platform_offers(items, ranked_cards[:limit], retrieval_intent)
                mode_banner = (
                    f"[Search mode: {env.api_budget_mode} | reason={env.api_budget_reason} "
                    f"| platforms={len(eval_report['platforms'])}]"
                )
                if items:
                    obs = (
                        f"{mode_banner}\n{eval_report['summary']}\n\n"
                        f"{_format_products_observation(items, max_items=limit)}"
                    )
                else:
                    failed_note = (
                        f" Unavailable sources: {', '.join(dict.fromkeys(env.failed_sources))}."
                        if env.failed_sources
                        else ""
                    )
                    obs = (
                        f"{mode_banner}\n0 genuinely matching products found across live platforms and DB.{failed_note} "
                        "Try broadening keywords or checking DB connectors, or tell the user honestly if unavailable."
                    )
                count = len(items)

            elif tool_name == "search_catalog_db":
                query = str(args.get("query") or req.message).strip()
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                if category not in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}:
                    category = None
                price_min = max(
                    (int(value) for value in (args.get("price_min"), search_intent.price_min) if value is not None),
                    default=None,
                )
                price_max = min(
                    (int(value) for value in (args.get("price_max"), search_intent.price_max) if value is not None),
                    default=None,
                )
                limit = min(max(int(args.get("limit") or 15), 5), 40)

                if self._search_engine is not None:
                    query_hint = self._intent_parser.parse_deterministic(query, locale=search_intent.locale)
                    retrieval_intent = search_intent.model_copy(
                        update={
                            "raw_query": query,
                            "category": category or search_intent.category,
                            "keywords_vi": query_hint.keywords_vi or search_intent.keywords_vi,
                            "keywords_en": query_hint.keywords_en or search_intent.keywords_en,
                            "gender": args.get("gender") or search_intent.gender,
                            "color": args.get("color") or search_intent.color,
                            "brand": tool_brand,
                            "price_min": price_min,
                            "price_max": price_max,
                        }
                    )
                    results = await self._search_engine.search(
                        retrieval_intent,
                        all_sources=False,
                        strategy="db_connectors",
                        session_key=env.session_key,
                    )
                    env.failed_sources.extend(results.failed_sources)
                    if not env.connector_stats:
                        env.connector_stats = list(results.connector_stats)
                    ranked = self._ranking.rank(results.products, retrieval_intent)
                    by_id = {p.id: p for p in results.products}
                    env.search_matches.update((card.id, by_id[card.id]) for card in ranked)
                    raw_items = [by_id[c.id] for c in cover_product_sources(ranked, limit)]
                else:
                    query_embedding: list[float] | None = None
                    try:
                        query_embedding = await asyncio.wait_for(self._llm.embed_text(query), timeout=2.5)
                    except Exception:
                        query_embedding = None

                    terms = [t for t in query.split() if len(t) >= 2]
                    if query and query not in terms:
                        terms.insert(0, query)
                    if tool_brand:
                        terms.append(tool_brand)

                    from app.connectors.context_enrichment import (
                        OCCASION_FORBIDDEN_SUBCATEGORIES,
                        canonical_occasion,
                    )

                    arg_gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                    eff_gender = arg_gender if arg_gender in {"male", "female", "unisex"} else search_intent.gender
                    occ = canonical_occasion(search_intent.occasion)
                    excl_subcats = list(search_intent.exclude_subcategories)
                    if occ and not search_intent.keywords_vi:
                        excl_subcats.extend(OCCASION_FORBIDDEN_SUBCATEGORIES.get(occ, ()))

                    raw_items = await self._repo.search_products(
                        query_terms=terms,
                        category=category or search_intent.category,
                        sources=search_intent.include_sources or None,
                        exclude_sources=search_intent.exclude_sources or None,
                        price_min=price_min,
                        price_max=price_max,
                        query_embedding=query_embedding,
                        limit=limit,
                        brand=tool_brand,
                        gender=eff_gender,
                        occasions=[occ] if occ else None,
                        climate=search_intent.climate,
                        style=search_intent.style,
                        exclude_subcategories=excl_subcats or None,
                    )
                items = [
                    p
                    for p in raw_items
                    if not (self._repo.name == "supabase" and is_placeholder_product(p))
                    and not is_unrequested_intimate_or_swim(p.title, req.message)
                ]
                env.register_products(items)
                obs = (
                    _format_products_observation(items)
                    if items
                    else "0 matching products found in DB. Try search_live_platforms or adjust filters."
                )
                count = len(items)

            elif tool_name == "search_live_web":
                query = str(args.get("query") or req.message).strip()
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                color = str(args.get("color")).strip().lower() if args.get("color") else None
                price_max = min(
                    (int(value) for value in (args.get("price_max"), search_intent.price_max) if value is not None),
                    default=None,
                )
                limit = min(max(int(args.get("limit") or 8), 3), 15)

                resolved_cat = (
                    category
                    if category in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
                    else search_intent.category
                )
                arg_source = str(args.get("source") or "").strip().lower()
                include_sources = list(search_intent.include_sources)
                if arg_source:
                    try:
                        parsed_src = ProductSource(arg_source)
                        if parsed_src not in include_sources:
                            include_sources.append(parsed_src)
                    except ValueError:
                        pass
                web_intent = ParsedIntent(
                    raw_query=query,
                    category=resolved_cat,
                    keywords_vi=[query],
                    gender=gender if gender in {"male", "female", "unisex"} else None,
                    color=color,
                    brand=tool_brand,
                    price_min=search_intent.price_min,
                    price_max=price_max,
                    include_sources=include_sources,
                    exclude_sources=search_intent.exclude_sources,
                )

                allow_gemini_live = True
                budget_note = "live_first"
                if self._api_budget is not None:
                    allow_gemini_live, budget_note = self._api_budget.can_use_live_gemini(env.session_key)
                    if not allow_gemini_live:
                        env.api_budget_mode = "db_connectors"
                        env.api_budget_reason = budget_note

                only_shopee_tiktok = arg_source in {"shopee", "tiktok_shop"} or (
                    bool(include_sources) and all(s.value in {"shopee", "tiktok_shop"} for s in include_sources)
                )
                mp_gemini_only = self._marketplace_search is not None and list(
                    getattr(self._marketplace_search, "active_backends", [])
                ) == ["gemini_grounding"]

                web_tasks: list[tuple[str, Any]] = []
                if self._marketplace_search is not None and self._marketplace_search.is_enabled:
                    if not mp_gemini_only or (
                        allow_gemini_live
                        and (only_shopee_tiktok or self._gemini_web is None or not self._gemini_web.is_enabled)
                    ):
                        if self._api_budget is not None and mp_gemini_only:
                            self._api_budget.record_api_call(env.session_key, kind="live_search")
                        web_tasks.append(
                            ("shopee_tiktok_search", self._marketplace_search.search(web_intent, limit=limit))
                        )
                if (
                    self._gemini_web is not None
                    and self._gemini_web.is_enabled
                    and allow_gemini_live
                    and not only_shopee_tiktok
                ):
                    if self._api_budget is not None:
                        self._api_budget.record_api_call(env.session_key, kind="live_search")
                    web_tasks.append(("gemini_web_search", self._gemini_web.search(web_intent, limit=limit)))
                if (
                    self._tiki_live is not None
                    and self._tiki_live.is_enabled
                    and not (self._api_budget and self._api_budget.is_connector_cooled_down("tiki_live"))
                ):
                    web_tasks.append(("tiki_live", self._tiki_live.search(web_intent, limit=limit)))
                if self._brand_shops is not None and self._brand_shops.is_enabled:
                    web_tasks.append((self._brand_shops.name, self._brand_shops.search(web_intent, limit=limit)))
                if self._shopify_storefront is not None and self._shopify_storefront.is_enabled:
                    web_tasks.append(
                        (self._shopify_storefront.name, self._shopify_storefront.search(web_intent, limit=limit))
                    )

                found: list[Product] = []
                if not web_tasks:
                    obs = (
                        f"Live web Gemini search paused ({budget_note}); switch to DB connectors "
                        "(search_catalog_db / query_db_structured)."
                        if not allow_gemini_live
                        else "Live web search connectors are not configured in this environment."
                    )
                    count = 0
                else:
                    results = await asyncio.gather(*(coro for _, coro in web_tasks), return_exceptions=True)
                    for (src_name, _), res in zip(web_tasks, results, strict=False):
                        if isinstance(res, BaseException):
                            env.failed_sources.append(src_name)
                            if (
                                self._api_budget is not None
                                and src_name in {"gemini_web_search", "shopee_tiktok_search"}
                                and ApiBudgetGovernor.is_rate_limit_error(res)
                            ):
                                self._api_budget.record_rate_limit("gemini")
                                env.api_budget_mode = "db_connectors"
                                env.api_budget_reason = "gemini_429_rate_limited"
                            continue
                        for p in res:
                            if not is_unrequested_intimate_or_swim(p.title, req.message):
                                found.append(p)
                    env.register_products(found, from_web=True)
                    eval_report = evaluate_cross_platform_offers(found, intent=web_intent)
                    obs = (
                        f"{eval_report['summary']}\n\n{_format_products_observation(found)}"
                        if found
                        else _format_products_observation(found)
                    )
                    count = len(found)

            elif tool_name == "inspect_product":
                pid = str(args.get("product_id") or "").strip()
                prod = env.collected_products.get(pid)
                if prod is None and pid:
                    fetched = await self._repo.get_products_by_ids([pid])
                    if fetched:
                        prod = fetched[0]
                        env.register_products([prod])
                if prod is None:
                    obs = f"Product '{pid}' not found."
                    count = 0
                else:
                    obs = json.dumps(
                        {
                            "id": prod.id,
                            "title": prod.title,
                            "brand": prod.brand,
                            "category": prod.category,
                            "price": prod.price,
                            "original_price": prod.original_price,
                            "rating": prod.rating,
                            "rating_count": prod.rating_count,
                            "sold_count": prod.sold_count,
                            "shop_name": prod.shop_name,
                            "url": prod.effective_buy_url,
                            "attributes": prod.attributes,
                        },
                        ensure_ascii=False,
                    )
                    count = 1

            elif tool_name == "extract_product_url":
                url = str(args.get("url") or "").strip()
                if not self._extractor or not url:
                    obs = "URL extractor unavailable or URL missing."
                    count = 0
                else:
                    extracted = await self._extractor.extract_product(url)
                    if extracted is None:
                        obs = f"Could not extract product data from {url}."
                        count = 0
                    else:
                        env.register_products([extracted], from_web=True)
                        obs = _format_products_observation([extracted], max_items=1)
                        count = 1

            elif tool_name == "compose_outfit":
                if not self._outfit_tools:
                    obs = "Outfit composer unavailable."
                    count = 0
                else:
                    anchor_id = str(args.get("anchor_product_id") or "").strip()
                    anchor_product: Product | None = env.collected_products.get(anchor_id) if anchor_id else None
                    if anchor_id and anchor_product is None:
                        fetched = await self._repo.get_products_by_ids([anchor_id])
                        if fetched:
                            anchor_product = fetched[0]
                            env.register_products([anchor_product])
                    # Auto-detect anchor from previously shown chat products when user says "style this" / "món này" / "#1"
                    if anchor_product is None and req.previous_products:
                        msg_norm = normalize_vi(req.message)
                        picked_idx: int | None = None
                        m_num = re.search(r"(?:#|so\s*|thu\s*)(\d+)\b", msg_norm)
                        if m_num:
                            idx_val = int(m_num.group(1)) - 1
                            if 0 <= idx_val < len(req.previous_products):
                                picked_idx = idx_val
                        elif any(
                            cue in msg_norm
                            for cue in (
                                "this",
                                "it",
                                "that",
                                "first",
                                "mon nay",
                                "cai nay",
                                "ao nay",
                                "quan nay",
                                "doi nay",
                                "vay nay",
                                "tui nay",
                                "dau tien",
                                "phoi voi",
                                "style",
                                "outfit",
                            )
                        ):
                            picked_idx = 0
                        if picked_idx is not None:
                            cand_id = req.previous_products[picked_idx].id
                            anchor_product = env.collected_products.get(cand_id)

                    valid_slots = {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags"}
                    raw_slots = args.get("slots") or []
                    slots = [str(s).strip().lower() for s in raw_slots if str(s).strip().lower() in valid_slots]
                    if anchor_product is not None:
                        slots = [s for s in slots if s != anchor_product.category]
                        if not slots:
                            slots = complementary_slots_for(anchor_product.category)
                    elif not slots:
                        slots = ["tops", "bottoms", "shoes"]
                    slots = list(dict.fromkeys(slots))[:3]

                    occasion = str(args.get("occasion") or search_intent.occasion or "casual").strip().lower()
                    gender_arg = str(args.get("gender") or "").strip().lower()
                    gender: str | None = gender_arg if gender_arg in {"male", "female", "unisex"} else None
                    if gender is None and anchor_product is not None:
                        ag = infer_gender(
                            anchor_product.title,
                            default=str(anchor_product.attributes.get("gender") or "unisex"),
                        )
                        if ag in {"male", "female"}:
                            gender = ag
                    if gender is None:
                        gender = search_intent.gender or (req.profile.gender if req.profile else None)

                    budget_max = (
                        int(args["budget_max"])
                        if args.get("budget_max") is not None
                        else (search_intent.price_max or req.price_max)
                    )
                    locked_items: list[OutfitItemSpec] = []
                    if anchor_product is not None:
                        anchor_imgs = normalize_product_images(anchor_product.images)
                        locked_items.append(
                            OutfitItemSpec(
                                slot=anchor_product.category,
                                title=anchor_product.title,
                                category=anchor_product.category,
                                color=anchor_product.attributes.get("color"),
                                style=anchor_product.attributes.get("style"),
                                gender=infer_gender(
                                    anchor_product.title,
                                    default=str(anchor_product.attributes.get("gender") or "unisex"),
                                ),
                                price=anchor_product.price,
                                product_id=anchor_product.id,
                                image_url=anchor_imgs[0] if anchor_imgs else None,
                                buy_url=anchor_product.effective_buy_url,
                                locked=True,
                            )
                        )

                    slot_budget = int(budget_max * 0.75) if (budget_max and len(slots) >= 2) else budget_max
                    alt_resps = await asyncio.gather(
                        *(
                            self._outfit_tools.find_alternatives(
                                FindAlternativesRequest(
                                    slot=slot,
                                    occasion=occasion,
                                    gender=gender,
                                    budget_max=slot_budget,
                                    limit=6,
                                )
                            )
                            for slot in slots
                        ),
                        return_exceptions=True,
                    )
                    candidate_slots: dict[str, list[Any]] = {}
                    for slot, resp in zip(slots, alt_resps, strict=False):
                        if isinstance(resp, BaseException):
                            continue
                        candidate_slots[slot] = resp.candidates
                        for cand in resp.candidates:
                            if cand.product is not None:
                                c = cand.product
                                env.register_products(
                                    [
                                        Product(
                                            id=c.id,
                                            source=c.source,
                                            external_id=c.external_id,
                                            title=c.title,
                                            brand=c.brand,
                                            category=c.category,
                                            attributes=c.attributes,
                                            price=c.price,
                                            original_price=c.original_price,
                                            rating=c.rating,
                                            rating_count=c.rating_count,
                                            sold_count=c.sold_count,
                                            shop_name=c.shop_name,
                                            shop_badge=c.shop_badge,
                                            url=c.url,
                                            affiliate_url=c.affiliate_url,
                                            images=normalize_product_images(c.images),
                                        )
                                    ]
                                )

                    composed = self._outfit_tools.compose_outfits(
                        ComposeOutfitsRequest(
                            locked_items=locked_items,
                            candidate_slots=candidate_slots,
                            occasion=occasion,
                            budget_max=budget_max,
                            num_combos=3,
                        )
                    )
                    if not composed.combos:
                        obs = "No complete outfit combos found from catalog. Try search_catalog_db or search_live_web."
                        count = 0
                    else:
                        best_combo = composed.combos[0]
                        env.composed_outfit_ids = [
                            it.product_id
                            for it in best_combo.items
                            if it.product_id and it.product_id in env.collected_products
                        ]
                        lines = [f"Composed {len(composed.combos)} gender-coherent outfit combos:"]
                        for combo in composed.combos:
                            item_desc = " + ".join(
                                f"[{it.product_id}] ({it.slot}{', locked' if it.locked else ''}) {it.title} ({it.price:,}đ)"
                                for it in combo.items
                            )
                            lines.append(
                                f"- {combo.combo_id}: extra_cost={combo.total_new_price:,}đ | score={combo.harmony_score} | {combo.reason} | {item_desc}"
                            )
                        obs = "\n".join(lines)
                        count = len(composed.combos)

            elif tool_name == "query_db_structured":
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                if category not in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}:
                    category = None
                gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                if gender not in {"male", "female", "unisex"}:
                    gender = None
                brand = str(args.get("brand")).strip() if args.get("brand") else None
                color = str(args.get("color")).strip().lower() if args.get("color") else None
                source = str(args.get("source")).strip().lower() if args.get("source") else None
                sort_by = str(args.get("sort_by") or "sold_desc").strip().lower()
                price_min = int(args["price_min"]) if args.get("price_min") is not None else req.price_min
                price_max = int(args["price_max"]) if args.get("price_max") is not None else req.price_max
                limit = min(max(int(args.get("limit") or 15), 5), 30)

                if self._gemini_db is not None:
                    items = await self._gemini_db.query_structured(
                        category=category,
                        brand=brand,
                        gender=gender,
                        color=color,
                        source=source,
                        price_min=price_min,
                        price_max=price_max,
                        sort_by=sort_by,
                        limit=limit,
                        raw_query=req.message,
                    )
                else:
                    items = await self._repo.query_structured(
                        category=category,
                        brand=brand,
                        gender=gender,
                        color=color,
                        price_min=price_min,
                        price_max=price_max,
                        sort_by=sort_by,
                        limit=limit,
                    )
                    items = [p for p in items if not is_unrequested_intimate_or_swim(p.title, req.message)]
                env.register_products(items)
                obs = _format_products_observation(items)
                count = len(items)

            elif tool_name == "get_db_catalog_stats":
                budget_max = int(args["budget_max"]) if args.get("budget_max") is not None else None
                if self._gemini_db is not None:
                    stats = await self._gemini_db.get_catalog_stats(budget_max=budget_max)
                else:
                    stats = await self._repo.get_catalog_stats(budget_max=budget_max)
                obs = json.dumps(stats, ensure_ascii=False)
                count = int(stats.get("total_products") or 0)

            elif tool_name == "update_db_product":
                pid = str(args.get("product_id") or "").strip()
                attrs_patch = {
                    k: args[k] for k in ("gender", "color", "material", "style", "fit") if args.get(k) is not None
                }
                cat = str(args["category"]).strip().lower() if args.get("category") else None
                br = str(args["brand"]).strip() if args.get("brand") is not None else None
                pr = int(args["price"]) if args.get("price") is not None else None
                if not pid:
                    obs = "product_id is required."
                    count = 0
                else:
                    updater = self._gemini_db if self._gemini_db is not None else self._repo
                    updated = await updater.update_product_fields(
                        pid,
                        category=cat,
                        brand=br,
                        price=pr,
                        attributes_patch=attrs_patch or None,
                    )
                    if updated is None:
                        obs = f"Product '{pid}' not found in database."
                        count = 0
                    else:
                        env.register_products([updated])
                        obs = f"Updated product '{pid}' successfully."
                        count = 1

            elif tool_name == "save_products_to_db":
                pids = [str(x) for x in (args.get("product_ids") or []) if str(x) in env.collected_products]
                to_save = [env.collected_products[pid] for pid in pids]
                if not to_save:
                    obs = "No matching product IDs to save."
                    count = 0
                elif self._gemini_db is not None:
                    saved = await self._gemini_db.ingest_products(to_save)
                    obs = f"Saved {saved} products with embeddings into database."
                    count = saved
                else:
                    saved = await self._repo.upsert_products(to_save)
                    obs = f"Saved {saved} products into database."
                    count = saved

            elif tool_name == "evaluate_offers_and_reviews":
                raw_ids = [str(x) for x in (args.get("product_ids") or []) if str(x) in env.collected_products]
                target_products = (
                    [env.collected_products[pid] for pid in raw_ids]
                    if raw_ids
                    else list(env.collected_products.values())
                )
                if not target_products:
                    obs = "No products collected yet to evaluate across platforms."
                    count = 0
                else:
                    eval_cards = self._ranking.rank(target_products, search_intent, relevance_threshold=0.0001)
                    report = evaluate_cross_platform_offers(target_products, eval_cards, search_intent)
                    obs = json.dumps(report, ensure_ascii=False)
                    count = int(report.get("total_evaluated") or 0)

            elif tool_name == "list_connector_status":
                seen_names: set[str] = set()
                conn_objs: list[Any] = []
                for conn in (
                    *self._all_connectors,
                    self._gemini_db,
                    self._gemini_web,
                    self._marketplace_search,
                    self._tiki_live,
                    self._brand_shops,
                    self._shopify_storefront,
                ):
                    if conn is None or conn.name in seen_names:
                        continue
                    seen_names.add(conn.name)
                    conn_objs.append(conn)
                connector_rows = []
                for conn in conn_objs:
                    row: dict[str, Any] = {
                        "name": conn.name,
                        "enabled": bool(conn.is_enabled),
                        "source": conn.source.value if getattr(conn, "source", None) else "multi",
                        "cooled_down": bool(
                            self._api_budget is not None and self._api_budget.is_connector_cooled_down(conn.name)
                        ),
                    }
                    if hasattr(conn, "active_backends"):
                        row["active_backends"] = list(conn.active_backends)
                    connector_rows.append(row)
                payload = {
                    "db_backend": self._repo.name,
                    "connectors": connector_rows,
                    "api_budget": self._api_budget.snapshot(env.session_key)
                    if self._api_budget is not None
                    else {"recommended_mode": env.api_budget_mode, "reason": env.api_budget_reason},
                    "web_functions": [
                        "open_style_studio",
                        "open_search_page",
                        "save_outfit",
                        "update_profile",
                        "apply_chips",
                    ],
                }
                obs = json.dumps(payload, ensure_ascii=False)
                count = len(connector_rows)

            elif tool_name == "trigger_web_action":
                web_action = str(args.get("web_action") or "").strip().lower()
                allowed_actions = {
                    "open_style_studio",
                    "open_search_page",
                    "save_outfit",
                    "update_profile",
                    "apply_chips",
                }
                if web_action not in allowed_actions:
                    obs = f"Unsupported web_action '{web_action}'. Allowed: {sorted(allowed_actions)}."
                    count = 0
                else:
                    locale = _detect_locale(req.message, req.locale)
                    en = locale == "en"

                    def _product_snapshot(prod: Product) -> dict[str, Any]:
                        imgs = normalize_product_images(prod.images)
                        return {
                            "id": prod.id,
                            "source": prod.source.value,
                            "title": prod.title,
                            "brand": prod.brand,
                            "category": prod.category,
                            "price": prod.price,
                            "shop_name": prod.shop_name,
                            "url": prod.effective_buy_url,
                            "image_url": imgs[0] if imgs else None,
                            "images": imgs[:3],
                            "attributes": prod.attributes,
                        }

                    action_payload: dict[str, Any] = {}
                    label = ""
                    if web_action == "open_style_studio":
                        pid = str(args.get("product_id") or "").strip()
                        if not pid:
                            cand_ids = [
                                *(str(x) for x in (args.get("product_ids") or [])),
                                *env.composed_outfit_ids,
                                *env.selected_product_ids,
                                *(pp.id for pp in req.previous_products[:1]),
                            ]
                            pid = next((cid for cid in cand_ids if cid in env.collected_products), "")
                        if pid and pid in env.collected_products:
                            action_payload["product"] = _product_snapshot(env.collected_products[pid])
                        if args.get("occasion") or search_intent.occasion:
                            action_payload["occasion"] = str(args.get("occasion") or search_intent.occasion).lower()
                        if args.get("gender") or search_intent.gender:
                            action_payload["gender"] = str(args.get("gender") or search_intent.gender).lower()
                        if args.get("budget_max") is not None or search_intent.price_max is not None:
                            action_payload["budget_max"] = int(
                                args["budget_max"] if args.get("budget_max") is not None else search_intent.price_max
                            )
                        if args.get("query"):
                            action_payload["query"] = str(args["query"]).strip()
                        action_payload["auto_compose"] = True
                        label = "Open in Style Studio" if en else "Mở trong Style Studio"

                    elif web_action == "open_search_page":
                        action_payload["query"] = str(args.get("query") or req.message).strip()
                        for key in ("category", "gender", "brand", "color", "source"):
                            val = args.get(key) or getattr(search_intent, key, None)
                            if val:
                                action_payload[key] = str(val).strip()
                        if args.get("budget_max") is not None or search_intent.price_max is not None:
                            action_payload["price_max"] = int(
                                args["budget_max"] if args.get("budget_max") is not None else search_intent.price_max
                            )
                        valid_chips = [
                            str(c).strip().lower()
                            for c in (args.get("chips") or [])
                            if str(c).strip().lower() in {"cheapest", "premium", "top_rated", "best_selling"}
                        ]
                        if valid_chips:
                            action_payload["chips"] = valid_chips
                        label = "Open full Search view" if en else "Mở trang Tìm kiếm"

                    elif web_action == "save_outfit":
                        raw_ids = [str(x) for x in (args.get("product_ids") or []) if str(x) in env.collected_products]
                        if not raw_ids:
                            raw_ids = [
                                cid
                                for cid in (env.composed_outfit_ids or env.selected_product_ids)
                                if cid in env.collected_products
                            ]
                        chosen_prods = [env.collected_products[cid] for cid in list(dict.fromkeys(raw_ids))[:6]]
                        if not chosen_prods:
                            obs = "No verified products available to save as an outfit. Compose or search first."
                            count = 0
                            action_payload = {}
                        else:
                            action_payload = {
                                "title": str(args.get("title") or "").strip()
                                or ("Saved Outfit" if en else "Bộ trang phục đã lưu"),
                                "occasion": str(args.get("occasion") or search_intent.occasion or "casual").lower(),
                                "items": [_product_snapshot(p) for p in chosen_prods],
                                "total_price": sum(p.price for p in chosen_prods),
                            }
                            label = "Save outfit" if en else "Lưu bộ trang phục"

                    elif web_action == "update_profile":
                        patch: dict[str, Any] = {}
                        g = str(args.get("gender") or "").strip().lower()
                        if g in {"male", "female", "unisex"}:
                            patch["gender"] = g
                        sz = str(args.get("size") or "").strip().upper()
                        if sz in {"XS", "S", "M", "L", "XL", "XXL"}:
                            patch["size"] = sz
                        if args.get("height_cm") is not None:
                            h = int(args["height_cm"])
                            if 120 <= h <= 220:
                                patch["height_cm"] = h
                        if args.get("weight_kg") is not None:
                            w = int(args["weight_kg"])
                            if 30 <= w <= 180:
                                patch["weight_kg"] = w
                        if args.get("budget_max") is not None and int(args["budget_max"]) > 0:
                            patch["budget_max"] = int(args["budget_max"])
                        if not patch:
                            obs = "No valid profile fields provided to update."
                            count = 0
                            action_payload = {}
                        else:
                            action_payload = patch
                            label = "Update profile" if en else "Cập nhật hồ sơ"

                    elif web_action == "apply_chips":
                        valid_chips = [
                            str(c).strip().lower()
                            for c in (args.get("chips") or [])
                            if str(c).strip().lower() in {"cheapest", "premium", "top_rated", "best_selling"}
                        ]
                        if not valid_chips:
                            obs = "No valid chips provided (allowed: cheapest, premium, top_rated, best_selling)."
                            count = 0
                            action_payload = {}
                        else:
                            action_payload = {"chips": valid_chips}
                            label = "Apply filter chips" if en else "Áp dụng bộ lọc nhanh"

                    if action_payload:
                        action_obj = {"action": web_action, "label": label, "payload": action_payload}
                        env.web_actions.append(action_obj)
                        obs = f"Queued web action '{web_action}': {json.dumps(action_payload, ensure_ascii=False)}"
                        count = 1
            else:
                obs = f"Unknown tool: {tool_name}"
                count = 0
        except Exception as exc:
            logger.warning("Agent tool '%s' failed: %s", tool_name, exc)
            err_msg = f"{type(exc).__name__}: {exc}"
            obs = f"Tool error ({tool_name}): {err_msg}"
            latency_ms = int((time.perf_counter() - t0) * 1000)
            return AgentTraceStep(
                step=step_num,
                tool=tool_name,
                arguments=args,
                observation=obs,
                result_count=0,
                latency_ms=latency_ms,
                error=err_msg,
            )

        latency_ms = int((time.perf_counter() - t0) * 1000)
        return AgentTraceStep(
            step=step_num,
            tool=tool_name,
            arguments=args,
            observation=obs,
            result_count=count,
            latency_ms=latency_ms,
        )

    def _build_context_header(self, env_or_req: AgentEnvironment | ChatStreamRequest) -> str:
        if isinstance(env_or_req, AgentEnvironment):
            req = env_or_req.request
            turn_mode = env_or_req.turn_mode
            budget_str = f"{env_or_req.api_budget_mode}({env_or_req.api_budget_reason})"
        else:
            req = env_or_req
            turn_mode = "query_only"
            budget_str = "live_first"

        ui_filters: list[str] = [f"turn_mode={turn_mode}", f"api_budget={budget_str}"]
        if req.chips:
            ui_filters.append(f"chips={[c.value for c in req.chips]}")
        if req.price_min is not None or req.price_max is not None:
            ui_filters.append(f"budget={req.price_min or 0}..{req.price_max or 'unlimited'} VND")
        if req.sources:
            ui_filters.append(f"sources={[s.value for s in req.sources]}")
        if req.previous_intent:
            ui_filters.append(f"previous_intent={json.dumps(req.previous_intent, ensure_ascii=False)}")
        header = f"[Context | ui_locale={req.locale} | {'; '.join(ui_filters)}]"
        if req.previous_products:
            prev_lines = ["[Previously shown products]"]
            for idx, pp in enumerate(req.previous_products[:8], start=1):
                color = pp.attributes.get("color") or "-"
                gender = pp.attributes.get("gender") or "-"
                prev_lines.append(
                    f"#{idx} id={pp.id} | cat={pp.category} | {pp.title} | {pp.price:,}đ | color={color} | gender={gender}"
                )
            return header + "\n" + "\n".join(prev_lines)
        return header

    def _build_step_prompt(self, env: AgentEnvironment, step_num: int) -> str:
        req = env.request
        history_lines = [f"{m.role.upper()}: {_history_snippet(m.content, 300)}" for m in req.history[-6:]]
        history_block = "\n".join(history_lines) if history_lines else "(empty)"

        trace_blocks: list[str] = []
        for t in env.trace:
            trace_blocks.append(
                f"[Step {t.step} Tool: {t.tool}({json.dumps(t.arguments, ensure_ascii=False)})]\n"
                f"Observation:\n{t.observation}"
            )
        trace_text = "\n\n".join(trace_blocks) if trace_blocks else "(no tool calls yet)"

        remaining = self._max_steps - step_num
        step_note = (
            "This is your FINAL step — you MUST return action='finish' or action='clarify'."
            if remaining <= 0
            else f"You have {remaining} step(s) left after this one."
        )

        return (
            f"{self._build_context_header(env)}\n"
            f"Recent conversation history:\n{history_block}\n\n"
            f"Current user message: {req.message}\n\n"
            f"Tool execution history this turn:\n{trace_text}\n\n"
            f"{step_note}"
        )

    def _schedule_background_persist(self, products: list[Product]) -> None:
        if not products or self._repo.name != "supabase":
            return

        async def _persist() -> None:
            try:
                if self._gemini_db is not None:
                    await self._gemini_db.ingest_products(products[:10])
                else:
                    await self._repo.upsert_products(products[:10])
            except Exception as exc:
                logger.debug("Agent background persist skipped: %s", exc)

        task = asyncio.create_task(_persist())
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    def _build_cards_from_selection(
        self,
        env: AgentEnvironment,
        selected_ids: list[str],
        locale: str,
    ) -> list[ProductCard]:
        chosen: list[Product] = []
        seen: set[str] = set()
        for pid in selected_ids:
            p = env.collected_products.get(pid)
            if p is not None and p.id not in seen:
                seen.add(p.id)
                chosen.append(p)

        if not chosen:
            return []

        base_intent = env.search_intent or ParsedIntent(raw_query=env.request.message, locale=locale)
        chosen_cats = {p.category for p in chosen}
        is_outfit_selection = bool(env.composed_outfit_ids) or any(t.tool == "compose_outfit" for t in env.trace)
        rank_intent = (
            base_intent.model_copy(update={"category": None})
            if is_outfit_selection and len(chosen_cats) > 1
            else base_intent
        )
        real_chosen = [p for p in chosen if not is_placeholder_product(p)]
        if real_chosen or self._repo.name == "supabase":
            chosen = real_chosen
        cards: list[ProductCard] = []
        now = datetime.now(UTC)
        for p in chosen:
            if is_outfit_selection:
                # Never run single-item keyword/brand/subtype gates on multi-slot outfit pieces —
                # doing so would silently wipe out every complementary item!
                if p.price <= 0 or (p.currency or "VND").upper() != "VND":
                    continue
                if is_unrequested_intimate_or_swim(p.title, env.request.message):
                    continue
                fetched = p.fetched_at if p.fetched_at.tzinfo else p.fetched_at.replace(tzinfo=UTC)
                cards.append(
                    ProductCard(
                        id=p.id,
                        source=p.source,
                        external_id=p.external_id,
                        title=p.title,
                        brand=p.brand,
                        category=p.category,
                        price=p.price,
                        original_price=p.original_price,
                        currency=p.currency,
                        rating=p.rating,
                        rating_count=p.rating_count,
                        sold_count=p.sold_count,
                        shop_name=p.shop_name,
                        shop_badge=p.shop_badge,
                        url=p.url,
                        affiliate_url=p.affiliate_url,
                        images=normalize_product_images(p.images),
                        attributes=p.attributes,
                        why_recommended=build_why_recommended(p, rank_intent),
                        relevance_score=0.9,
                        final_score=0.9,
                        fetched_at=fetched,
                        updated_minutes_ago=max(0, int((now - fetched).total_seconds() // 60)),
                    )
                )
            else:
                ranked_one = self._ranking.rank([p], rank_intent, relevance_threshold=0.0001)
                if ranked_one:
                    cards.extend(ranked_one)
            if len(cards) >= env.request.limit:
                break
        if len(cards) >= 2 and not is_outfit_selection:
            cards, _ = group_and_compare_prices(dedupe_ranked_cards(cards))
        return cards

    async def _run_gemini_native_loop(
        self,
        env: AgentEnvironment,
        t0: float,
    ) -> AsyncGenerator[str, None]:
        """Native Gemini API Function Calling loop (`google-genai` tools + Part.from_function_response)."""
        from google.genai import types

        assert self._gemini_provider is not None
        client = self._gemini_provider._client
        model = self._gemini_provider._model
        req = env.request
        locale_guess = _detect_locale(req.message, req.locale)
        tool_bundle = _build_gemini_tool_declarations(env.turn_mode)

        contents: list[Any] = []
        for msg in req.history[-6:]:
            role = "model" if msg.role == "assistant" else "user"
            contents.append(
                types.Content(role=role, parts=[types.Part.from_text(text=_history_snippet(msg.content, 400))])
            )
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=f"{self._build_context_header(env)}\n{req.message}")],
            )
        )

        final_reply = ""
        answer_only_attempted = False
        for step_num in range(1, self._max_steps + 1):
            elapsed = time.perf_counter() - t0
            over_budget = elapsed >= self._total_timeout
            if over_budget:
                # Out of time: instead of breaking with an empty reply (which surfaces a canned
                # "found N options" message and unrelated cards), give the model ONE tool-less turn
                # to answer from what the tools already gathered.
                if answer_only_attempted or not env.trace:
                    logger.warning("Gemini native agent loop reached timeout (%.1fs) at step %d", elapsed, step_num)
                    break
                logger.warning(
                    "Gemini native agent loop over budget (%.1fs) at step %d; forcing answer-only turn",
                    elapsed,
                    step_num,
                )
                answer_only_attempted = True

            allow_tools = step_num < self._max_steps and env.turn_mode != "conversational" and not over_budget
            thinking_cfg = None
            if hasattr(types, "ThinkingConfig"):
                try:
                    eff_level = (
                        self._thinking_level
                        if self._thinking_level in {"minimal", "low", "medium", "high"}
                        else "minimal"
                    )
                    if model.startswith("gemini-3") and hasattr(types, "ThinkingLevel"):
                        level_enum = getattr(types.ThinkingLevel, eff_level.upper(), eff_level)
                        thinking_cfg = types.ThinkingConfig(thinking_level=level_enum)
                    elif eff_level in {"medium", "high"} and hasattr(types, "ThinkingLevel"):
                        level_enum = getattr(types.ThinkingLevel, eff_level.upper(), eff_level)
                        thinking_cfg = types.ThinkingConfig(thinking_level=level_enum)
                    else:
                        thinking_cfg = types.ThinkingConfig(thinking_budget=0)
                except Exception:
                    thinking_cfg = None
            # Answer-only turns after tool use: Gemini may still emit function calls when the tools are
            # simply omitted (earlier turns hold function-call parts), so declare them with mode=NONE.
            answer_only = not allow_tools and bool(env.trace) and env.turn_mode != "conversational"
            tool_config = None
            if answer_only and hasattr(types, "ToolConfig") and hasattr(types, "FunctionCallingConfig"):
                tool_config = types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode="NONE"))
            config = types.GenerateContentConfig(
                system_instruction=GEMINI_NATIVE_AGENT_PROMPT + (req.profile.prompt_context() if req.profile else ""),
                tools=[tool_bundle] if (allow_tools or tool_config is not None) else None,
                tool_config=tool_config,
                thinking_config=thinking_cfg,
                temperature=0.2,
            )

            if self._api_budget is not None:
                self._api_budget.record_api_call(env.session_key, kind="general")

            try:
                if hasattr(self._gemini_provider, "call_native_fc"):
                    response, model = await self._gemini_provider.call_native_fc(contents, config, timeout_seconds=12.0)
                else:

                    def _call_model(curr_contents=contents, curr_config=config):
                        nonlocal model
                        try:
                            return client.models.generate_content(
                                model=model,
                                contents=curr_contents,
                                config=curr_config,
                            )
                        except Exception as exc:
                            msg = str(exc)
                            if ("404" in msg or "NOT_FOUND" in msg) and model != "gemini-3.5-flash-lite":
                                resp = client.models.generate_content(
                                    model="gemini-3.5-flash-lite",
                                    contents=curr_contents,
                                    config=curr_config,
                                )
                                model = "gemini-3.5-flash-lite"
                                self._gemini_provider._model = "gemini-3.5-flash-lite"
                                return resp
                            raise

                    response = await asyncio.wait_for(asyncio.to_thread(_call_model), timeout=12.0)
            except Exception as exc:
                if self._api_budget is not None and (
                    ApiBudgetGovernor.is_rate_limit_error(exc) or isinstance(exc, TimeoutError)
                ):
                    self._api_budget.record_rate_limit("gemini")
                    if self._api_budget.is_provider_cooled_down("gemini"):
                        env.api_budget_mode = "db_connectors"
                        env.api_budget_reason = "gemini_429_rate_limited"
                raise

            usage_meta = getattr(response, "usage_metadata", None)
            env.add_usage(
                TokenUsage(
                    input_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                    output_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                    model=model,
                )
            )

            fn_calls = list(getattr(response, "function_calls", None) or [])
            if not fn_calls or not allow_tools:
                # On a tool-less turn, never run more tools: keep whatever text the model wrote.
                final_reply = _response_text(response)
                break

            # Preserve the model's function-call turn in contents
            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)

            calls_to_run = fn_calls[:3]
            first_name = str(getattr(calls_to_run[0], "name", "") or "search_live_platforms")
            yield _format_sse(
                "status",
                {
                    "step": f"tool:{first_name}",
                    "message": self._tool_status_label(first_name, locale_guess),
                },
            )

            step_results = await asyncio.gather(
                *(
                    self._execute_tool(
                        env,
                        str(getattr(fc, "name", "") or ""),
                        dict(getattr(fc, "args", None) or {}),
                        step_num,
                    )
                    for fc in calls_to_run
                )
            )
            env.trace.extend(step_results)

            if env.clarify_request is not None:
                break

            # Fast exit when Gemini called `present_products` AND already wrote the final text reply in the same turn
            if all(str(getattr(fc, "name", "")) == "present_products" for fc in calls_to_run):
                inline_text = str(getattr(response, "text", "") or "").strip()
                if inline_text:
                    final_reply = inline_text
                    break

            response_parts = [
                types.Part.from_function_response(
                    name=res.tool,
                    response={"result": res.observation, "count": res.result_count},
                )
                for res in step_results
            ]
            contents.append(types.Content(role="user", parts=response_parts))

        # Store final reply on env via sentinel attribute for unified emission
        env._final_reply = final_reply  # type: ignore[attr-defined]
        env._final_locale = _detect_locale(final_reply or req.message, locale_guess)  # type: ignore[attr-defined]

    async def _run_structured_loop(
        self,
        env: AgentEnvironment,
        t0: float,
        *,
        llm_override: LLMProvider | None = None,
    ) -> AsyncGenerator[str, None]:
        """Provider-agnostic typed structured-output ReAct loop (for OpenAI, Ollama, failover, or tests)."""
        active_llm = llm_override or self._llm
        final_decision: AgentDecision | None = None
        for step_num in range(1, self._max_steps + 1):
            elapsed = time.perf_counter() - t0
            if elapsed >= self._total_timeout:
                logger.warning("Structured agent loop reached timeout (%.1fs) at step %d", elapsed, step_num)
                break

            prompt = self._build_step_prompt(env, step_num=step_num)
            if self._api_budget is not None and active_llm.name == "gemini":
                self._api_budget.record_api_call(env.session_key, kind="general")
            decision, usage = await active_llm.generate_structured(
                prompt=prompt,
                response_model=AgentDecision,
                system_instruction=AGENT_STRUCTURED_PROMPT
                + (env.request.profile.prompt_context() if env.request.profile else ""),
                temperature=0.15,
            )
            env.add_usage(usage)

            if decision is None:
                if step_num == 1:
                    detail = getattr(active_llm, "last_error", None)
                    msg = (
                        f"AgentRuntime received no LLM decision on step 1 ({active_llm.name}: {detail})"
                        if detail
                        else f"AgentRuntime received no LLM decision on step 1 ({active_llm.name})"
                    )
                    raise RuntimeError(msg)
                break

            if decision.action == "clarify" and decision.clarify is not None:
                env.clarify_request = decision.clarify
                env._final_locale = decision.detected_locale  # type: ignore[attr-defined]
                return

            if decision.action == "finish" or not decision.tool_calls or step_num == self._max_steps:
                final_decision = decision
                break

            calls = decision.tool_calls[:3]
            first_tool = calls[0].tool
            yield _format_sse(
                "status",
                {
                    "step": f"tool:{first_tool}",
                    "message": self._tool_status_label(first_tool, decision.detected_locale),
                },
            )
            step_results = await asyncio.gather(
                *(self._execute_tool(env, call.tool, call.to_arguments(), step_num) for call in calls)
            )
            env.trace.extend(step_results)

        if final_decision is not None:
            env.selected_product_ids = list(final_decision.selected_product_ids)
            env._final_reply = final_decision.reply  # type: ignore[attr-defined]
            env._final_locale = final_decision.detected_locale  # type: ignore[attr-defined]
        else:
            env._final_reply = ""  # type: ignore[attr-defined]
            env._final_locale = _detect_locale(env.request.message, env.request.locale)  # type: ignore[attr-defined]

    async def run_stream(
        self,
        req: ChatStreamRequest,
        trace_id: str,
    ) -> AsyncGenerator[str, None]:
        """
        Execute the multi-step agent loop (native Gemini Function Calling when GeminiProvider is active,
        with seamless failover to OpenAI/structured loop on Gemini 429 cooldown) and stream SSE events.
        """
        t0 = time.perf_counter()
        intent = self._intent_parser.parse_deterministic(req.message, req.locale, req.previous_intent, req.profile)
        brand = await self._intent_parser.resolve_brand(req.message, intent)
        lower_bounds = [value for value in (intent.price_min, req.price_min) if value is not None]
        upper_bounds = [value for value in (intent.price_max, req.price_max) if value is not None]
        intent = intent.model_copy(
            update={
                "price_min": max(lower_bounds, default=None),
                "price_max": min(upper_bounds, default=None),
                "chips": list(dict.fromkeys([*intent.chips, *req.chips])),
                "include_sources": list(req.sources or intent.include_sources),
                "brand": brand,
                **({"is_conversational": False, "needs_clarification": False, "clarify": None} if brand else {}),
            }
        )
        session_key = ApiBudgetGovernor.session_key(req.conversation_id, req.user_id)
        turn_mode = classify_turn_mode(
            req.message,
            intent,
            has_previous_products=bool(req.previous_products),
        )
        budget_mode, budget_reason = (
            self._api_budget.recommended_search_mode(session_key)
            if self._api_budget is not None
            else ("live_first", "live_first")
        )
        env = AgentEnvironment(
            request=req,
            search_intent=apply_profile_defaults(intent, req.profile),
            turn_mode=turn_mode,
            session_key=session_key,
            api_budget_mode=budget_mode,
            api_budget_reason=budget_reason,
        )
        prev_product_ids: set[str] = set()
        if req.previous_products:
            prev_prods = [pp.to_product() for pp in req.previous_products]
            prev_product_ids = {p.id for p in prev_prods}
            env.register_products(prev_prods)

        yield _format_sse(
            "status",
            {
                "step": "agent_thinking",
                "message": "Thinking & planning next action..."
                if req.locale == "en"
                else "Đang suy nghĩ và lên kế hoạch xử lý...",
            },
        )

        active_pipeline_mode = "gemini_native_fc" if self.uses_native_gemini_fc else "structured_agent"
        active_llm_provider = self._llm.name
        local_fallback_reason: str | None = None

        if self.uses_native_gemini_fc:
            fallback_clouds = _resolve_non_gemini_cloud_llms(self._llm)

            async def _run_failover_rotation(reason_prefix: str) -> AsyncGenerator[str, None]:
                nonlocal active_pipeline_mode, active_llm_provider, local_fallback_reason
                if not fallback_clouds:
                    raise RuntimeError("No healthy failover LLM provider available.")
                n_fb = len(fallback_clouds)
                start_idx = self._failover_cursor % n_fb
                ordered_fb = [fallback_clouds[(start_idx + i) % n_fb] for i in range(n_fb)]
                # Proactively advance cursor so consecutive failover requests rotate across all backup free AI APIs
                self._failover_cursor = (start_idx + 1) % n_fb
                last_fail_exc: Exception | None = None
                for cand_llm in ordered_fb:
                    try:
                        active_pipeline_mode = "structured_agent_failover"
                        active_llm_provider = cand_llm.name
                        local_fallback_reason = f"{reason_prefix}:{cand_llm.name}"
                        async for status_ev in self._run_structured_loop(env, t0=t0, llm_override=cand_llm):
                            yield status_ev
                        return
                    except Exception as fail_exc:
                        last_fail_exc = fail_exc
                        logger.warning("Failover provider '%s' failed (%s); trying next.", cand_llm.name, fail_exc)
                        continue
                if last_fail_exc is not None:
                    raise last_fail_exc
                raise RuntimeError("No healthy failover LLM provider available.")

            if self._api_budget is not None and self._api_budget.is_provider_cooled_down("gemini"):
                if fallback_clouds:
                    async for status_ev in _run_failover_rotation("gemini_cooldown_failover"):
                        yield status_ev
                else:
                    rem = self._api_budget.provider_cooldown_remaining("gemini")
                    raise RuntimeError(f"429 RESOURCE_EXHAUSTED: gemini cooldown ({rem}s)")
            else:
                try:
                    async for status_ev in self._run_gemini_native_loop(env, t0=t0):
                        yield status_ev
                except Exception as exc:
                    err_up = str(exc).upper()
                    is_rotatable_fail = (
                        ApiBudgetGovernor.is_rate_limit_error(exc)
                        or isinstance(exc, TimeoutError)
                        or any(
                            tok in err_up
                            for tok in (
                                "TIMEOUT",
                                "UNAVAILABLE",
                                "503",
                                "403",
                                "PERMISSION_DENIED",
                                "401",
                                "UNAUTHENTICATED",
                            )
                        )
                    )
                    if is_rotatable_fail and fallback_clouds:
                        logger.warning(
                            "Gemini pool unavailable (%s); rotating across %d backup AI provider(s).",
                            exc,
                            len(fallback_clouds),
                        )
                        reason = (
                            "gemini_auth_failover"
                            if any(t in err_up for t in ("403", "PERMISSION_DENIED", "401", "UNAUTHENTICATED"))
                            else "gemini_429_failover"
                        )
                        async for status_ev in _run_failover_rotation(reason):
                            yield status_ev
                    else:
                        raise
        else:
            async for status_ev in self._run_structured_loop(env, t0=t0):
                yield status_ev

        locale = str(getattr(env, "_final_locale", _detect_locale(req.message, req.locale)))

        if env.clarify_request is not None:
            intent_payload = ParsedIntent(
                raw_query=req.message,
                locale=locale,
                needs_clarification=True,
                clarify=env.clarify_request,
            )
            yield _format_sse("intent", intent_payload.model_dump(mode="json"))
            yield _format_sse("clarify", env.clarify_request.model_dump(mode="json"))
            latency_ms = int((time.perf_counter() - t0) * 1000)
            yield _format_sse(
                "done",
                {
                    "trace_id": trace_id,
                    "latency_ms": latency_ms,
                    "estimated_cost_vnd": env.total_usage.estimated_cost_vnd(),
                    "total_found": 0,
                    "needs_clarification": True,
                    "agent_steps": len(env.trace),
                },
            )
            return

        selected_ids = list(env.selected_product_ids)
        _search_tool_names = {
            "search_live_platforms",
            "search_catalog_db",
            "query_db_structured",
            "search_live_web",
            "compose_outfit",
            "extract_product_url",
        }
        any_search_found = any(t.tool in _search_tool_names and t.result_count > 0 for t in env.trace)
        if not selected_ids and env.composed_outfit_ids:
            selected_ids = list(env.composed_outfit_ids)
        elif not selected_ids and any_search_found and env.collected_products:
            fresh_ids = [pid for pid in env.collected_products if pid not in prev_product_ids]
            selected_ids = fresh_ids or list(env.collected_products)

        cards = self._build_cards_from_selection(env, selected_ids, locale=locale)
        if not cards and any_search_found and len(selected_ids) < len(env.collected_products):
            fresh_ids = [pid for pid in env.collected_products if pid not in prev_product_ids]
            cards = self._build_cards_from_selection(env, fresh_ids or list(env.collected_products), locale=locale)
        total_found = len(cards)
        user_text = normalize_vi(req.message)
        has_explicit_count = re.search(
            r"\b(?:\d+|mot|hai|ba|bon|nam|one|two|three|four|five)\s+"
            r"(?:san pham|lua chon|mon|mau|products?|items?|options?)\b",
            user_text,
        )
        if (
            env.turn_mode == "query_only"
            and env.search_matches
            and not has_explicit_count
            and not re.search(r"\b(?:so sanh|compare|comparison)\b", user_text)
            and not is_previous_products_followup(
                req.message, intent, has_previous_products=bool(req.previous_products)
            )
        ):
            matches = list(env.search_matches.values())
            real_matches = [product for product in matches if not is_placeholder_product(product)]
            if real_matches or self._repo.name == "supabase":
                matches = real_matches
            ranked = self._ranking.rank(matches, intent)
            if ranked:
                grouped, _ = group_and_compare_prices(dedupe_ranked_cards(ranked))
                browse = grouped[: req.limit] if intent.chips else cover_product_sources(grouped, req.limit)
                # Items the model presented (and describes in its reply) lead; ranked matches fill the rest.
                presented = cards if env.selected_product_ids else []
                presented_ids = {c.id for c in presented}
                cards = [*presented, *(c for c in browse if c.id not in presented_ids)][
                    : max(req.limit, len(presented))
                ]
                total_found = len(presented_ids | {c.id for c in grouped})

        is_conversational = not env.trace and not cards

        if env.discovered_web_products:
            self._schedule_background_persist(env.discovered_web_products)

        reply_text = strip_internal_product_ids(str(getattr(env, "_final_reply", "") or "")).strip()
        inferred_cat = cards[0].category if cards and len({c.category for c in cards}) == 1 else None
        intent_out = intent.model_copy(
            update={
                "locale": locale,
                "category": inferred_cat or intent.category,
                "is_conversational": is_conversational,
                "conversational_reply": reply_text if is_conversational else None,
                "needs_clarification": False,
                "clarify": None,
            }
        )
        yield _format_sse("intent", intent_out.model_dump(mode="json"))

        if cards:
            yield _format_sse(
                "products",
                {
                    "items": [c.model_dump(mode="json") for c in cards],
                    "total": total_found,
                    "relaxed_constraints": [],
                    "failed_sources": list(dict.fromkeys(env.failed_sources)),
                },
            )

        for action_obj in env.web_actions:
            yield _format_sse("action", action_obj)

        if not reply_text:
            if cards:
                reply_text = (
                    f"Mình đã tìm được {len(cards)} lựa chọn phù hợp nhất cho bạn bên dưới."
                    if locale == "vi"
                    else f"Here are {len(cards)} matching options I found for you below."
                )
            else:
                reply_text = (
                    "Mình chưa tìm thấy sản phẩm phù hợp. Bạn thử cho mình thêm thông tin về loại đồ hoặc tầm giá nhé!"
                    if locale == "vi"
                    else "I couldn't find matching products yet. Tell me the item type or budget and I'll check again!"
                )

        words = reply_text.split(" ")
        chunk_size = 6
        for idx in range(0, len(words), chunk_size):
            piece = " ".join(words[idx : idx + chunk_size])
            if idx + chunk_size < len(words):
                piece += " "
            yield _format_sse("token", {"text": piece})

        latency_ms = int((time.perf_counter() - t0) * 1000)
        total_cost = env.total_usage.estimated_cost_vnd()
        failed_sources = list(dict.fromkeys(env.failed_sources))
        budget_snapshot = (
            self._api_budget.snapshot(env.session_key)
            if self._api_budget is not None
            else {"recommended_mode": env.api_budget_mode, "reason": env.api_budget_reason}
        )
        telemetry = {
            "trace_id": trace_id,
            "query": req.message,
            "locale": locale,
            "pipeline_mode": active_pipeline_mode,
            "turn_mode": env.turn_mode,
            "api_budget": {
                "mode_used": env.api_budget_mode,
                "reason": env.api_budget_reason,
                **budget_snapshot,
            },
            "llm_provider": active_llm_provider,
            "gemini_model": getattr(self._gemini_provider, "_model", None),
            "thinking_level": self._thinking_level if active_pipeline_mode == "gemini_native_fc" else None,
            "fallback_reason": local_fallback_reason,
            "latency_ms": latency_ms,
            "result_count": total_found,
            "collected_count": len(env.collected_products),
            "selected_product_ids": selected_ids,
            "web_actions": [a["action"] for a in env.web_actions],
            "connector_stats": env.connector_stats,
            "failed_sources": failed_sources,
            "input_tokens": env.total_usage.input_tokens,
            "output_tokens": env.total_usage.output_tokens,
            "estimated_cost_vnd": total_cost,
            "steps": [
                {
                    "step": s.step,
                    "stage": f"tool:{s.tool}",
                    "args": s.arguments,
                    "result_count": s.result_count,
                    "latency_ms": s.latency_ms,
                    "error": s.error,
                }
                for s in env.trace
            ],
        }
        self._obs.record_trace(telemetry)
        await self._obs.log_search(
            trace_id=trace_id,
            query=req.message,
            latency_ms=latency_ms,
            estimated_cost_vnd=total_cost,
            result_count=total_found,
            failed_sources=failed_sources,
            user_id=req.user_id,
            telemetry=telemetry,
        )

        yield _format_sse("telemetry", telemetry)
        yield _format_sse(
            "done",
            {
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "estimated_cost_vnd": total_cost,
                "total_found": total_found,
                "needs_clarification": False,
                "agent_steps": len(env.trace),
                "telemetry": telemetry,
            },
        )
