from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.gemini_db import GeminiDatabaseConnector, is_unrequested_intimate_or_swim
from app.connectors.gemini_web_search import GeminiWebSearchConnector
from app.connectors.tiki import TikiPublicConnector
from app.pipeline.outfit_tools import OutfitToolsService
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine
from app.providers.database import CatalogRepository
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.outfit import ComposeOutfitsRequest, FindAlternativesRequest
from app.schemas.product import Product, ProductCard

logger = logging.getLogger(__name__)


AGENT_SYSTEM_PROMPT = """You are MoMo AI Fashion Agent — an autonomous shopping & styling agent operating inside a tool environment.

At each step, inspect the conversation history, user message, and previous tool observations, then choose ONE action:
1. "call_tools": Invoke 1 to 3 tools in parallel to query the database, search the live web, inspect a product, extract a pasted URL, compose an outfit, or save discovered products to the database.
2. "clarify": Ask at most 1 concise clarifying question (with 3-4 quick_replies) ONLY when the user asks a very broad shopping request (like "đồ đi đám cưới") with no item type, no gender, and no budget.
3. "finish": Reply directly to the user and optionally select verified product IDs from tool observations to display as product cards.

Available tools:
- search_catalog_db(query: str, category?: "tops"|"bottoms"|"outerwear"|"dresses"|"shoes"|"bags"|"accessories", gender?: "male"|"female"|"unisex", color?: str, brand?: str, price_min?: int, price_max?: int, limit?: int)
  Searches the Supabase/SQLite fashion database using hybrid vector + keyword retrieval.
- search_live_web(query: str, category?: str, gender?: str, color?: str, price_max?: int, limit?: int)
  Searches real Vietnamese & global fashion stores live on the web via Google Search grounding / live connectors. Use this whenever search_catalog_db returns fewer than 3 relevant items, misses part of a combo/set, or has poor matches.
- inspect_product(product_id: str)
  Reads detailed attributes (material, color, style, sizes, rating, sold_count, shop, url) of a product already found or stored in the database.
- extract_product_url(url: str)
  Extracts real title, price, brand, and attributes from a product URL pasted by the user.
- compose_outfit(slots: list[str], occasion?: str, gender?: str, budget_max?: int)
  Finds candidates across multiple garment slots (e.g. ["tops", "bottoms"]) and builds color-harmonious outfit combos within budget.
- save_products_to_db(product_ids: list[str])
  Embeds and saves newly discovered web products into the catalog database for future searches.

CRITICAL AGENT RULES:
- Match the user's language strictly: if the user writes Vietnamese (even casually or with typos), set detected_locale="vi" and reply in natural Vietnamese; if English, set detected_locale="en" and reply in English.
- If the user is just chatting, greeting, acknowledging ("ok", "ok k", "cảm ơn"), expressing frustration/profanity ("má mày"), or asking general fashion advice ("phối màu xanh rêu với màu gì đẹp?") WITHOUT asking to find products, immediately choose action="finish" with selected_product_ids=[] and NO tool calls.
- When the user asks for a multi-item set (e.g. "set áo quần tầm 300k"), you can call search_catalog_db in parallel for tops and bottoms, OR call compose_outfit, and if DB matches are weak/sparse, follow up with search_live_web!
- NEVER select irrelevant items in selected_product_ids (e.g., never include swimwear/bikini/underwear unless explicitly requested). Only select IDs that actually appeared in your tool observations.
- NEVER invent prices, ratings, shops, or URLs. In your final reply, keep it concise, helpful, and grounded strictly in observed tool results.
"""


class ToolCallRequest(BaseModel):
    tool: Literal[
        "search_catalog_db",
        "search_live_web",
        "inspect_product",
        "extract_product_url",
        "compose_outfit",
        "save_products_to_db",
    ]
    arguments: dict[str, Any] = Field(default_factory=dict)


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


@dataclass
class AgentTraceStep:
    step: int
    tool: str
    arguments: dict[str, Any]
    observation: str
    result_count: int = 0
    latency_ms: int = 0


@dataclass
class AgentEnvironment:
    """Per-turn stateful workspace where the LLM collects verified products and tool observations."""

    request: ChatStreamRequest
    collected_products: dict[str, Product] = field(default_factory=dict)
    discovered_web_products: list[Product] = field(default_factory=list)
    failed_sources: list[str] = field(default_factory=list)
    trace: list[AgentTraceStep] = field(default_factory=list)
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


def _format_products_observation(products: list[Product], max_items: int = 12) -> str:
    if not products:
        return "0 matching products found."
    lines = [f"Found {len(products)} products (showing top {min(len(products), max_items)}):"]
    for p in products[:max_items]:
        color = p.attributes.get("color") or "-"
        gender = p.attributes.get("gender") or "-"
        rating_str = f"{p.rating:.1f}★({p.rating_count})" if p.rating else "no-rating"
        lines.append(
            f"- id={p.id} | cat={p.category} | {p.title} | {p.price:,}đ | "
            f"brand={p.brand or p.shop_name} | color={color} | gender={gender} | {rating_str} | src={p.source.value}"
        )
    return "\n".join(lines)


class MomoAgentRuntime:
    """
    True tool-calling ReAct agent environment for MOMO AI Agent.
    Gives the LLM direct, grounded access to the database, live web search, URL extractor,
    outfit composer, and DB enrichment tools in a bounded multi-step loop.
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
        enabled: bool = True,
        max_steps: int = 4,
        total_timeout_seconds: float = 22.0,
    ):
        self._llm = llm
        self._repo = repo
        self._ranking = ranking_engine
        self._obs = observability
        self._gemini_db = gemini_db
        self._gemini_web = gemini_web
        self._tiki_live = tiki_live
        self._extractor = extractor
        self._outfit_tools = outfit_tools
        self._enabled = enabled
        self._max_steps = max(1, min(max_steps, 6))
        self._total_timeout = total_timeout_seconds
        self._bg_tasks: set[asyncio.Task[Any]] = set()

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and self._llm.name != "local-heuristic")

    def _tool_status_label(self, tool_name: str, locale: str) -> str:
        vi_map = {
            "search_catalog_db": "Đang tra cứu kho sản phẩm trong database...",
            "search_live_web": "Đang tìm kiếm trực tiếp trên web...",
            "inspect_product": "Đang kiểm tra chi tiết sản phẩm...",
            "extract_product_url": "Đang đọc thông tin từ đường link sản phẩm...",
            "compose_outfit": "Đang phối bộ trang phục phù hợp...",
            "save_products_to_db": "Đang lưu sản phẩm mới vào database...",
        }
        en_map = {
            "search_catalog_db": "Searching product database...",
            "search_live_web": "Searching live web stores...",
            "inspect_product": "Inspecting product details...",
            "extract_product_url": "Extracting product details from URL...",
            "compose_outfit": "Composing outfit combinations...",
            "save_products_to_db": "Saving discovered products to database...",
        }
        return (en_map if locale == "en" else vi_map).get(tool_name, "Processing...")

    async def _execute_tool(
        self,
        env: AgentEnvironment,
        call: ToolCallRequest,
        step_num: int,
    ) -> AgentTraceStep:
        t0 = time.perf_counter()
        args = call.arguments or {}
        req = env.request

        try:
            if call.tool == "search_catalog_db":
                query = str(args.get("query") or req.message).strip()
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                if category not in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}:
                    category = None
                price_min = int(args["price_min"]) if args.get("price_min") is not None else req.price_min
                price_max = int(args["price_max"]) if args.get("price_max") is not None else req.price_max
                limit = min(max(int(args.get("limit") or 15), 5), 40)

                query_embedding: list[float] | None = None
                try:
                    query_embedding = await asyncio.wait_for(self._llm.embed_text(query), timeout=2.5)
                except Exception:
                    query_embedding = None

                terms = [t for t in query.split() if len(t) >= 2]
                if query and query not in terms:
                    terms.insert(0, query)
                if args.get("brand"):
                    terms.append(str(args["brand"]))

                raw_items = await self._repo.search_products(
                    query_terms=terms,
                    category=category,
                    sources=req.sources or None,
                    price_min=price_min,
                    price_max=price_max,
                    query_embedding=query_embedding,
                    limit=limit,
                )
                # Filter out unrequested intimate/swimwear noise
                items = [p for p in raw_items if not is_unrequested_intimate_or_swim(p.title, req.message)]
                env.register_products(items)
                obs = _format_products_observation(items)
                count = len(items)

            elif call.tool == "search_live_web":
                query = str(args.get("query") or req.message).strip()
                category = str(args.get("category")).strip().lower() if args.get("category") else None
                gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                color = str(args.get("color")).strip().lower() if args.get("color") else None
                price_max = int(args["price_max"]) if args.get("price_max") is not None else req.price_max
                limit = min(max(int(args.get("limit") or 8), 3), 15)

                web_intent = ParsedIntent(
                    raw_query=query,
                    category=category
                    if category in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
                    else None,
                    keywords_vi=[query],
                    gender=gender if gender in {"male", "female", "unisex"} else None,
                    color=color,
                    price_min=req.price_min,
                    price_max=price_max,
                    include_sources=req.sources,
                )

                web_tasks: list[tuple[str, Any]] = []
                if self._gemini_web is not None and self._gemini_web.is_enabled:
                    web_tasks.append(("gemini_web_search", self._gemini_web.search(web_intent, limit=limit)))
                if self._tiki_live is not None and self._tiki_live.is_enabled:
                    web_tasks.append(("tiki_live", self._tiki_live.search(web_intent, limit=limit)))

                found: list[Product] = []
                if not web_tasks:
                    obs = "Live web search connectors are not configured in this environment."
                    count = 0
                else:
                    results = await asyncio.gather(*(coro for _, coro in web_tasks), return_exceptions=True)
                    for (src_name, _), res in zip(web_tasks, results, strict=False):
                        if isinstance(res, BaseException):
                            env.failed_sources.append(src_name)
                            continue
                        for p in res:
                            if not is_unrequested_intimate_or_swim(p.title, req.message):
                                found.append(p)
                    env.register_products(found, from_web=True)
                    obs = _format_products_observation(found)
                    count = len(found)

            elif call.tool == "inspect_product":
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

            elif call.tool == "extract_product_url":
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

            elif call.tool == "compose_outfit":
                if not self._outfit_tools:
                    obs = "Outfit composer unavailable."
                    count = 0
                else:
                    raw_slots = args.get("slots") or ["tops", "bottoms"]
                    slots = [
                        str(s).strip().lower()
                        for s in raw_slots
                        if str(s).strip().lower() in {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags"}
                    ][:3] or ["tops", "bottoms"]
                    occasion = str(args.get("occasion") or "casual").strip().lower()
                    gender = str(args.get("gender")).strip().lower() if args.get("gender") else None
                    budget_max = int(args["budget_max"]) if args.get("budget_max") is not None else req.price_max

                    slot_budget = int(budget_max * 0.75) if budget_max else None
                    alt_resps = await asyncio.gather(
                        *(
                            self._outfit_tools.find_alternatives(
                                FindAlternativesRequest(
                                    slot=slot,
                                    occasion=occasion,
                                    gender=gender,
                                    budget_max=slot_budget,
                                    limit=5,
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
                                # Reconstruct Product so it can be selected as a card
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
                                            images=c.images,
                                        )
                                    ]
                                )

                    composed = self._outfit_tools.compose_outfits(
                        ComposeOutfitsRequest(
                            candidate_slots=candidate_slots,
                            occasion=occasion,
                            budget_max=budget_max,
                            num_combos=3,
                        )
                    )
                    if not composed.combos:
                        obs = "No complete outfit combos fit within budget from DB alone. Try search_live_web."
                        count = 0
                    else:
                        lines = [f"Composed {len(composed.combos)} outfit combos:"]
                        for combo in composed.combos:
                            item_desc = " + ".join(
                                f"[{it.product_id}] {it.title} ({it.price:,}đ)" for it in combo.items
                            )
                            lines.append(
                                f"- {combo.combo_id}: total={combo.total_new_price:,}đ | score={combo.harmony_score} | {item_desc}"
                            )
                        obs = "\n".join(lines)
                        count = len(composed.combos)

            elif call.tool == "save_products_to_db":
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
            else:
                obs = f"Unknown tool: {call.tool}"
                count = 0
        except Exception as exc:
            logger.warning("Agent tool '%s' failed: %s", call.tool, exc)
            obs = f"Tool error ({call.tool}): {exc}"
            count = 0

        latency_ms = int((time.perf_counter() - t0) * 1000)
        return AgentTraceStep(
            step=step_num,
            tool=call.tool,
            arguments=args,
            observation=obs,
            result_count=count,
            latency_ms=latency_ms,
        )

    def _build_step_prompt(self, env: AgentEnvironment, step_num: int) -> str:
        req = env.request
        history_lines = [f"{m.role.upper()}: {m.content[:300]}" for m in req.history[-6:]]
        history_block = "\n".join(history_lines) if history_lines else "(empty)"

        ui_filters: list[str] = []
        if req.chips:
            ui_filters.append(f"chips={[c.value for c in req.chips]}")
        if req.price_min is not None or req.price_max is not None:
            ui_filters.append(f"budget={req.price_min or 0}..{req.price_max or 'unlimited'} VND")
        if req.sources:
            ui_filters.append(f"sources={[s.value for s in req.sources]}")
        if req.profile:
            ui_filters.append(f"profile={req.profile.model_dump(exclude_none=True)}")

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
            f"UI default locale: {req.locale}\n"
            f"Active UI filters: {', '.join(ui_filters) or 'none'}\n"
            f"Previous intent: {json.dumps(req.previous_intent, ensure_ascii=False) if req.previous_intent else 'none'}\n"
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

        intent = ParsedIntent(
            raw_query=env.request.message,
            locale=locale,
            chips=list(env.request.chips),
            price_min=env.request.price_min,
            price_max=env.request.price_max,
            include_sources=list(env.request.sources),
        )
        # Preserve LLM's curated order while formatting canonical ProductCards via RankingEngine
        cards: list[ProductCard] = []
        for p in chosen[: env.request.limit]:
            ranked_one = self._ranking.rank([p], intent, relevance_threshold=0.0)
            if ranked_one:
                cards.append(ranked_one[0])
            else:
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
                        images=p.images,
                        attributes=p.attributes,
                        fetched_at=p.fetched_at,
                    )
                )
        if len(cards) >= 2:
            cards, _ = group_and_compare_prices(cards)
        return cards

    async def run_stream(
        self,
        req: ChatStreamRequest,
        trace_id: str,
    ) -> AsyncGenerator[str, None] | None:
        """
        Execute the multi-step ReAct loop and yield SSE events.
        Raises RuntimeError if Step 1 fails to get a decision so orchestrator can fall back cleanly.
        """
        t0 = time.perf_counter()
        env = AgentEnvironment(request=req)
        final_decision: AgentDecision | None = None

        yield _format_sse(
            "status",
            {
                "step": "agent_thinking",
                "message": "Thinking & planning next action..."
                if req.locale == "en"
                else "Đang suy nghĩ và lên kế hoạch xử lý...",
            },
        )

        for step_num in range(1, self._max_steps + 1):
            elapsed = time.perf_counter() - t0
            if elapsed >= self._total_timeout:
                logger.warning("AgentRuntime reached total timeout (%.1fs) at step %d", elapsed, step_num)
                break

            prompt = self._build_step_prompt(env, step_num=step_num)
            decision, usage = await self._llm.generate_structured(
                prompt=prompt,
                response_model=AgentDecision,
                system_instruction=AGENT_SYSTEM_PROMPT,
                temperature=0.15,
            )
            env.add_usage(usage)

            if decision is None:
                if step_num == 1:
                    raise RuntimeError("AgentRuntime received no LLM decision on step 1")
                break

            if decision.action == "clarify" and decision.clarify is not None:
                intent_payload = ParsedIntent(
                    raw_query=req.message,
                    locale=decision.detected_locale,
                    needs_clarification=True,
                    clarify=decision.clarify,
                )
                yield _format_sse("intent", intent_payload.model_dump(mode="json"))
                yield _format_sse("clarify", decision.clarify.model_dump(mode="json"))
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

            if decision.action == "finish" or not decision.tool_calls or step_num == self._max_steps:
                final_decision = decision
                break

            # Execute up to 3 tool calls in parallel for this step
            calls = decision.tool_calls[:3]
            first_tool = calls[0].tool
            yield _format_sse(
                "status",
                {
                    "step": f"tool:{first_tool}",
                    "message": self._tool_status_label(first_tool, decision.detected_locale),
                },
            )
            step_results = await asyncio.gather(*(self._execute_tool(env, call, step_num) for call in calls))
            env.trace.extend(step_results)

        # Build final intent, cards, and reply
        locale = final_decision.detected_locale if final_decision else req.locale
        selected_ids = list(final_decision.selected_product_ids) if final_decision else []
        if not selected_ids and env.collected_products and env.trace and not (final_decision and final_decision.reply):
            selected_ids = list(env.collected_products.keys())[: req.limit]

        cards = self._build_cards_from_selection(env, selected_ids, locale=locale)
        is_conversational = not env.trace and not cards

        # Background persist any newly discovered web products to Supabase
        if env.discovered_web_products:
            self._schedule_background_persist(env.discovered_web_products)

        inferred_cat = cards[0].category if cards and len({c.category for c in cards}) == 1 else None
        intent_out = ParsedIntent(
            raw_query=req.message,
            locale=locale,
            category=inferred_cat,
            price_min=req.price_min,
            price_max=req.price_max,
            chips=list(req.chips),
            include_sources=list(req.sources),
            is_conversational=is_conversational,
            conversational_reply=final_decision.reply if (is_conversational and final_decision) else None,
        )
        yield _format_sse("intent", intent_out.model_dump(mode="json"))

        if cards:
            yield _format_sse(
                "products",
                {
                    "items": [c.model_dump(mode="json") for c in cards],
                    "total": len(cards),
                    "relaxed_constraints": [],
                    "failed_sources": list(dict.fromkeys(env.failed_sources)),
                },
            )

        reply_text = (final_decision.reply if final_decision else "").strip()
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
        await self._obs.log_search(
            trace_id=trace_id,
            query=req.message,
            latency_ms=latency_ms,
            estimated_cost_vnd=total_cost,
            result_count=len(cards),
            failed_sources=list(dict.fromkeys(env.failed_sources)),
            user_id=req.user_id,
        )

        yield _format_sse(
            "done",
            {
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "estimated_cost_vnd": total_cost,
                "total_found": len(cards),
                "needs_clarification": False,
                "agent_steps": len(env.trace),
            },
        )
