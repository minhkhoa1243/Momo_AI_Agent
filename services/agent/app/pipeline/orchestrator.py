from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from typing import Any

from app.connectors.normalizers import normalize_color
from app.pipeline.agent_runtime import MomoAgentRuntime
from app.pipeline.image_search import PhotoGarment, identify_photo
from app.pipeline.intent_parser import IntentParser
from app.pipeline.parallel_search import ParallelSearchEngine, ParallelSearchResult
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.product_rag import ProductRAG
from app.pipeline.ranking import RankingEngine, cover_product_sources
from app.providers.database import CatalogRepository, normalize_vi
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import Product, ProductCard, SearchRequest, SearchResponse

logger = logging.getLogger(__name__)


def format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _intent_snapshot(intent: ParsedIntent) -> dict[str, Any]:
    return {
        "category": intent.category,
        "brand": intent.brand,
        "color": intent.color,
        "gender": intent.gender,
        "price_min": intent.price_min,
        "price_max": intent.price_max,
        "keywords_vi": list(intent.keywords_vi[:8]),
        "chips": [c.value if hasattr(c, "value") else str(c) for c in intent.chips],
        "include_sources": list(intent.include_sources),
        "is_conversational": intent.is_conversational,
        "needs_clarification": intent.needs_clarification,
    }


class AgentOrchestrator:
    """
    B9: End-to-end 8-step shopping agent pipeline (Overview §9):
    1. Parse intent (+ multi-turn refinement)
    2. Branch if critical info missing -> 1 clarifying question
    3. Parallel search across connectors (5s timeout, Redis cache)
    4. Relevance gate + chip-weighted ranking
    5. Optional color relaxation while preserving the requested budget
    6. Cross-marketplace price comparison grouping
    7. Natural language intro summary (never invents prices/links)
    8. Emit telemetry & unit-economics event
    """

    def __init__(
        self,
        intent_parser: IntentParser,
        search_engine: ParallelSearchEngine,
        ranking_engine: RankingEngine,
        repo: CatalogRepository,
        llm: LLMProvider,
        observability: ObservabilityService,
        agent_runtime: MomoAgentRuntime | None = None,
    ):
        self._intent_parser = intent_parser
        self._search = search_engine
        self._ranking = ranking_engine
        self._repo = repo
        self._llm = llm
        self._rag = ProductRAG(llm)
        self._obs = observability
        self._agent_runtime = agent_runtime
        self._bg_tasks: set[asyncio.Task[Any]] = set()

    async def _execute_search_with_relaxation(
        self,
        intent: ParsedIntent,
        sort_by: str = "relevance",
        group_by_product: bool = True,
        *,
        all_sources: bool = True,
        search_meta: dict[str, Any] | None = None,
    ) -> tuple[list[ProductCard], list[str], list[str]]:
        """Search and rank valid offers, keeping price bounds fixed on every pass."""

        async def find(
            search_intent: ParsedIntent,
        ) -> tuple[ParallelSearchResult, list[ProductCard], dict[str, Any]]:
            result = await self._search.search(
                search_intent,
                all_sources=all_sources,
            )
            rank_diag: dict[str, Any] = {}
            ranked = self._ranking.rank(result.products, search_intent, sort_by=sort_by, diagnostics=rank_diag)
            return result, ranked, rank_diag

        relaxed: list[str] = []
        res, cards, rank_diag = await find(intent)
        failed_sources = res.failed_sources
        connector_stats = list(res.connector_stats)

        # Relaxation Step 1: Drop color filter if 0 results
        if not cards and intent.color:
            relaxed_intent = intent.model_copy(update={"color": None})
            res, cards, rank_diag = await find(relaxed_intent)
            failed_sources = list(dict.fromkeys([*failed_sources, *res.failed_sources]))
            if cards:
                relaxed.append(
                    f"Dropped the '{intent.color}' color filter"
                    if intent.locale == "en"
                    else f"Bỏ lọc màu '{intent.color}'"
                )
            connector_stats = list(res.connector_stats)

        # When real live products (non-placeholder images) are available alongside SQLite demo cards,
        # prefer real products so placeholder demo cards don't crowd out real photos/links.
        real_cards = [c for c in cards if c.images and not all("placehold.co" in str(u) for u in c.images)]
        if real_cards:
            cards = [c for c in cards if not c.images or not all("placehold.co" in str(u) for u in c.images)]

        # Self-enriching catalog: persist freshly fetched live products (with embeddings) to Supabase in background.
        if self._repo.name == "supabase" and not res.cache_hit and res.products:
            fresh_live = [
                p
                for p in res.products
                if p.text_embedding is None
                and p.semantic_score is None
                and p.images
                and not all("placehold.co" in str(u) for u in p.images)
            ][:10]
            if fresh_live:
                self._schedule_background_upsert(fresh_live)

        if group_by_product and cards:
            img_embeddings = {p.id: p.image_embedding for p in res.products if p.image_embedding}
            cards, groups = group_and_compare_prices(cards, image_embeddings=img_embeddings or None)
            for grp in groups:
                await self._repo.upsert_product_group(grp)

        if search_meta is not None:
            rank_diag["final_count"] = len(cards)
            rank_diag["top_candidates"] = [
                {
                    "id": c.id,
                    "source": c.source.value if hasattr(c.source, "value") else str(c.source),
                    "price": c.price,
                    "rating": c.rating,
                    "sold_count": c.sold_count,
                    "score": round(float(getattr(c, "score", 0.0) or 0.0), 3),
                }
                for c in cards[:5]
            ]
            search_meta["cache_hit"] = res.cache_hit
            search_meta["connector_stats"] = connector_stats
            search_meta["ranking_diagnostics"] = rank_diag

        return cards, relaxed, failed_sources

    def _schedule_background_upsert(self, products: list[Product]) -> None:
        """Fire-and-forget background task that enriches, embeds & upserts live-discovered products into Supabase."""

        async def _persist() -> None:
            try:
                from app.connectors.context_enrichment import (
                    build_contextual_embedding_text,
                    enrich_products_with_gemini_batch,
                )

                enriched = await enrich_products_with_gemini_batch(products, self._llm)
                if self._llm.embedding_backend is not None:
                    for idx, p in enumerate(enriched):
                        if p.text_embedding is None:
                            vec = await self._llm.embed_text(build_contextual_embedding_text(p))
                            if vec is None:
                                break
                            enriched[idx] = p.model_copy(update={"text_embedding": vec})
                await self._repo.upsert_products(enriched)
            except Exception as exc:
                logger.debug("Background live-product upsert skipped: %s", exc)

        task = asyncio.create_task(_persist())
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def _build_summary_text(
        self,
        intent: ParsedIntent,
        cards: list[ProductCard],
        relaxed: list[str],
        failed_sources: list[str],
    ) -> tuple[str, TokenUsage]:
        # RAG: retrieve verified cards, generate a constrained narrative, then render all
        # product facts deterministically from those same cards to prevent summary/card drift.
        return await self._rag.summarize(intent, cards, relaxed, failed_sources)

    async def _stream_photo_search(
        self, req: ChatStreamRequest, trace_id: str, started: float
    ) -> AsyncGenerator[str, None]:
        en = req.locale == "en"
        yield format_sse("status", {"step": "analyzing_image"})
        try:
            photo, usage = await identify_photo(self._llm, req.image_data or "", req.message, req.locale)
        except ValueError:
            yield format_sse(
                "error",
                {
                    "code": "IMAGE_INVALID",
                    "message": "Choose a valid image."
                    if en
                    else "Ảnh này không hợp lệ. Bạn thử chọn một ảnh khác nhé.",
                    "retryable": False,
                },
            )
            return
        except Exception:
            photo, usage = None, TokenUsage()

        if photo is None:
            yield format_sse(
                "error",
                {
                    "code": "IMAGE_SEARCH_UNAVAILABLE",
                    "message": "I couldn't analyze the photo right now. Try again in a moment."
                    if en
                    else "Tạm thời chưa phân tích được ảnh. Bạn thử lại sau ít phút nhé.",
                    "retryable": True,
                },
            )
            return

        cards: dict[str, ProductCard] = {}
        if photo.items:
            yield format_sse("status", {"step": "searching_sources"})
            filters = self._intent_parser.parse_deterministic(req.message, req.locale, profile=req.profile)
            min_prices = [p for p in (req.price_min, filters.price_min) if p is not None]
            max_prices = [p for p in (req.price_max, filters.price_max) if p is not None]

            async def find(item: PhotoGarment):
                brand = filters.brand
                if not brand and (visible_brand := item.visible_brand()):
                    detected = self._intent_parser.parse_deterministic(visible_brand, req.locale)
                    brand = await self._intent_parser.resolve_brand(visible_brand, detected) or visible_brand
                intent = ParsedIntent(
                    raw_query=item.keyword,
                    locale=req.locale,
                    category=item.category,
                    keywords_vi=[item.keyword],
                    color=normalize_color(item.color),
                    gender=filters.gender,
                    brand=brand,
                    price_min=max(min_prices, default=None),
                    price_max=min(max_prices, default=None),
                    chips=[*filters.chips, *req.chips],
                    include_sources=req.sources or filters.include_sources,
                    exclude_sources=filters.exclude_sources,
                )
                products, relaxed, failed = await self._execute_search_with_relaxation(intent, group_by_product=False)
                result = (item.matching_products(products), relaxed, failed)
                if not brand or result[0]:
                    return intent, result, None
                fallback_intent = intent.model_copy(update={"brand": None})
                alternatives, relaxed, failed = await self._execute_search_with_relaxation(
                    fallback_intent, group_by_product=False
                )
                return fallback_intent, (item.matching_products(alternatives), relaxed, [*result[2], *failed]), brand

            found = await asyncio.gather(*(find(item) for item in photo.items))
            if len(found) == 1:
                yield format_sse("intent", found[0][0].model_dump(mode="json"))
            for exact in (True, False):
                results = [result[0] for intent, result, _ in found if bool(intent.brand) == exact]
                for rank in range(req.limit):
                    for result in results:
                        if rank < len(result) and len(cards) < req.limit:
                            product = result[rank]
                            cards.setdefault(product.id, product)
            if cards:
                yield format_sse(
                    "products",
                    {
                        "items": [c.model_dump(mode="json") for c in cards.values()],
                        "total": len(cards),
                        "relaxed_constraints": list(
                            dict.fromkeys(entry for _, (_, relaxed, _), _ in found for entry in relaxed)
                        ),
                        "failed_sources": list(
                            dict.fromkeys(entry for _, (_, _, failed), _ in found for entry in failed)
                        ),
                    },
                )
            labels = ", ".join(item.label for item in photo.items)
            summary = (
                f"I identified: {labels}. "
                + ("Here are similar products." if cards else "No similar products matched your filters.")
                if en
                else f"Mình nhận ra: {labels}. "
                + (
                    "Đây là các sản phẩm tương tự."
                    if cards
                    else "Chưa tìm được sản phẩm tương tự với tiêu chí của bạn."
                )
            )
            missing_brands = ", ".join(dict.fromkeys(brand for _, _, brand in found if brand))
            if missing_brands:
                summary += (
                    f" I couldn't find a matching item from {missing_brands}."
                    if en
                    else f" Chưa tìm được món đúng hãng {missing_brands}."
                )
            elif any(intent.brand for intent, result, _ in found if result[0]):
                summary += " Same-brand results are shown first." if en else " Kết quả cùng thương hiệu được xếp trước."
        else:
            summary = (
                "I couldn't identify a fashion item. Try a clearer photo."
                if en
                else "Mình chưa nhận ra món thời trang nào. Bạn thử ảnh rõ hơn nhé."
            )
        latency_ms = int((time.perf_counter() - started) * 1000)
        photo_failed_sources = (
            list(dict.fromkeys(entry for _, (_, _, failed), _ in found for entry in failed)) if photo.items else []
        )
        photo_telemetry = {
            "trace_id": trace_id,
            "query": req.message or "[photo_search]",
            "locale": req.locale,
            "pipeline_mode": "photo_search",
            "routing_decision": "photo_search",
            "llm_provider": self._llm.name,
            "gemini_model": None,
            "fallback_reason": None,
            "latency_ms": latency_ms,
            "result_count": len(cards),
            "failed_sources": photo_failed_sources,
            "estimated_cost_vnd": usage.estimated_cost_vnd(),
            "steps": [
                {
                    "step": 1,
                    "stage": "photo_identify_and_search",
                    "result_count": len(cards),
                    "latency_ms": latency_ms,
                    "error": f"failed_sources={photo_failed_sources}" if photo_failed_sources else None,
                }
            ],
        }
        if hasattr(self._obs, "record_trace"):
            self._obs.record_trace(photo_telemetry)
        yield format_sse("token", {"text": summary})
        yield format_sse("telemetry", photo_telemetry)
        yield format_sse(
            "done",
            {
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "estimated_cost_vnd": usage.estimated_cost_vnd(),
                "total_found": len(cards),
                "needs_clarification": False,
                "telemetry": photo_telemetry,
            },
        )

    async def stream_chat(self, req: ChatStreamRequest) -> AsyncGenerator[str, None]:
        t0 = time.perf_counter()
        trace_id = self._obs.new_trace_id()
        fallback_reason: str | None = None
        routing_decision = "deterministic_only"
        gemini_model: str | None = None
        if self._agent_runtime is not None:
            gemini_model = getattr(getattr(self._agent_runtime, "_gemini_provider", None), "_model", None)
        try:
            if req.image_data:
                async for event in self._stream_photo_search(req, trace_id, t0):
                    yield event
                return
            runtime = self._agent_runtime
            if runtime is not None and runtime.is_enabled:
                preview = self._intent_parser.parse_deterministic(
                    req.message, req.locale, req.previous_intent, req.profile
                )
                norm = normalize_vi(req.message)
                shopping_words = bool(re.search(r"\b(?:tim|mua|search|find|buy|san pham)\b", norm))
                styling_question = re.search(r"\b(?:nao duoc|nen mac|phoi .+ voi|how to style|what .+ wear)\b", norm)
                tool_request = re.search(
                    r"https?://|\b(?:thong ke|inventory|cap nhat|sua thong tin|update|database)\b", norm
                )
                direct_search = (
                    not (preview.is_conversational or tool_request)
                    and (shopping_words or not styling_question)
                    and (
                        preview.brand
                        or preview.category
                        or preview.is_refinement
                        or len(norm.split()) <= 3
                        or shopping_words
                    )
                )
                if direct_search:
                    routing_decision = "direct_search"
                    fallback_reason = "shopping_search_all_sources"
                else:
                    emitted_content = False
                    try:
                        async for event in runtime.run_stream(req, trace_id=trace_id):
                            if not event.startswith("event: status"):
                                emitted_content = True
                            yield event
                        return
                    except Exception as exc:
                        if emitted_content:
                            raise
                        routing_decision = "agent_runtime_fallback"
                        fallback_reason = f"{type(exc).__name__}: {exc}"
                        logger.warning("AgentRuntime fell back to deterministic pipeline: %s", fallback_reason)
            else:
                routing_decision = "agent_runtime_disabled"
                fallback_reason = (
                    "agent_runtime_not_wired"
                    if self._agent_runtime is None
                    else f"agent_runtime_disabled(llm={self._llm.name})"
                )

            steps_telemetry: list[dict[str, Any]] = []
            yield format_sse(
                "status",
                {
                    "step": "parsing_intent",
                    "message": "Analyzing your request..."
                    if req.locale == "en"
                    else "Đang phân tích yêu cầu của bạn...",
                },
            )

            t_intent = time.perf_counter()
            intent, usage_intent = await self._intent_parser.parse(
                message=req.message,
                locale=req.locale,
                ui_chips=req.chips,
                ui_price_min=req.price_min,
                ui_price_max=req.price_max,
                ui_sources=req.sources,
                previous_intent=req.previous_intent,
                profile=req.profile,
            )
            steps_telemetry.append(
                {
                    "step": 1,
                    "stage": "intent_parse",
                    "result_count": 1,
                    "latency_ms": int((time.perf_counter() - t_intent) * 1000),
                    "error": None,
                }
            )
            yield format_sse("intent", intent.model_dump(mode="json"))

            # Branch 1: Conversational / smalltalk / non-shopping message -> reply naturally without searching products
            if intent.is_conversational:
                reply_text = (intent.conversational_reply or "").strip()
                if not reply_text:
                    reply_text = (
                        "Chào bạn! Bạn muốn tìm món đồ, màu sắc hay tầm giá nào cứ nhắn mình nhé."
                        if intent.locale == "vi"
                        else "Hi! Tell me what item, style, or budget you'd like to find and I'll search for you."
                    )
                words = reply_text.split(" ")
                chunk_size = 6
                for idx in range(0, len(words), chunk_size):
                    piece = " ".join(words[idx : idx + chunk_size])
                    if idx + chunk_size < len(words):
                        piece += " "
                    yield format_sse("token", {"text": piece})
                latency_ms = int((time.perf_counter() - t0) * 1000)
                telemetry = {
                    "trace_id": trace_id,
                    "query": req.message,
                    "locale": intent.locale,
                    "pipeline_mode": "deterministic_fallback",
                    "routing_decision": routing_decision,
                    "llm_provider": self._llm.name,
                    "gemini_model": gemini_model,
                    "fallback_reason": fallback_reason,
                    "intent_snapshot": _intent_snapshot(intent),
                    "latency_ms": latency_ms,
                    "result_count": 0,
                    "failed_sources": [],
                    "steps": steps_telemetry,
                }
                self._obs.record_trace(telemetry)
                yield format_sse("telemetry", telemetry)
                yield format_sse(
                    "done",
                    {
                        "trace_id": trace_id,
                        "latency_ms": latency_ms,
                        "estimated_cost_vnd": usage_intent.estimated_cost_vnd(),
                        "total_found": 0,
                        "needs_clarification": False,
                        "telemetry": telemetry,
                    },
                )
                return

            # Branch 2: ask at most 1 clarifying question when critical info is missing
            if intent.needs_clarification and intent.clarify:
                yield format_sse("clarify", intent.clarify.model_dump(mode="json"))
                latency_ms = int((time.perf_counter() - t0) * 1000)
                telemetry = {
                    "trace_id": trace_id,
                    "query": req.message,
                    "locale": intent.locale,
                    "pipeline_mode": "deterministic_fallback",
                    "routing_decision": routing_decision,
                    "llm_provider": self._llm.name,
                    "gemini_model": gemini_model,
                    "fallback_reason": fallback_reason,
                    "intent_snapshot": _intent_snapshot(intent),
                    "latency_ms": latency_ms,
                    "result_count": 0,
                    "failed_sources": [],
                    "steps": steps_telemetry,
                }
                self._obs.record_trace(telemetry)
                yield format_sse("telemetry", telemetry)
                yield format_sse(
                    "done",
                    {
                        "trace_id": trace_id,
                        "latency_ms": latency_ms,
                        "estimated_cost_vnd": usage_intent.estimated_cost_vnd(),
                        "total_found": 0,
                        "needs_clarification": True,
                        "telemetry": telemetry,
                    },
                )
                return

            yield format_sse(
                "status",
                {
                    "step": "searching_sources",
                    "message": "Searching marketplaces & local brands..."
                    if req.locale == "en"
                    else "Đang tìm trên Tiki, Local Brands và các sàn đã lập chỉ mục...",
                },
            )

            t_search = time.perf_counter()
            search_meta: dict[str, Any] = {}
            cards, relaxed, failed_sources = await self._execute_search_with_relaxation(
                intent,
                search_meta=search_meta,
            )
            steps_telemetry.append(
                {
                    "step": 2,
                    "stage": "parallel_search_and_rank",
                    "result_count": len(cards),
                    "latency_ms": int((time.perf_counter() - t_search) * 1000),
                    "error": f"failed_sources={failed_sources}" if failed_sources else None,
                }
            )
            top_cards = cards[: req.limit] if intent.chips else cover_product_sources(cards, req.limit)

            yield format_sse(
                "products",
                {
                    "items": [c.model_dump(mode="json") for c in top_cards],
                    "total": len(cards),
                    "relaxed_constraints": relaxed,
                    "failed_sources": failed_sources,
                },
            )

            t_sum = time.perf_counter()
            summary_text, usage_summary = await self._build_summary_text(intent, cards, relaxed, failed_sources)
            steps_telemetry.append(
                {
                    "step": 3,
                    "stage": "product_rag_summary",
                    "result_count": len(top_cards),
                    "latency_ms": int((time.perf_counter() - t_sum) * 1000),
                    "error": None,
                }
            )
            # Stream summary in smooth chunks for typewriter UX
            words = summary_text.split(" ")
            chunk_size = 6
            for idx in range(0, len(words), chunk_size):
                piece = " ".join(words[idx : idx + chunk_size])
                if idx + chunk_size < len(words):
                    piece += " "
                yield format_sse("token", {"text": piece})

            latency_ms = int((time.perf_counter() - t0) * 1000)
            total_cost = usage_intent.estimated_cost_vnd() + usage_summary.estimated_cost_vnd()
            telemetry = {
                "trace_id": trace_id,
                "query": req.message,
                "locale": intent.locale,
                "pipeline_mode": "deterministic_fallback",
                "routing_decision": routing_decision,
                "cache_hit": search_meta.get("cache_hit", False),
                "llm_provider": self._llm.name,
                "gemini_model": gemini_model,
                "fallback_reason": fallback_reason,
                "intent_snapshot": _intent_snapshot(intent),
                "connector_stats": search_meta.get("connector_stats", []),
                "ranking_diagnostics": search_meta.get("ranking_diagnostics", {}),
                "latency_ms": latency_ms,
                "result_count": len(cards),
                "failed_sources": failed_sources,
                "relaxed_constraints": relaxed,
                "estimated_cost_vnd": total_cost,
                "steps": steps_telemetry,
            }
            self._obs.record_trace(telemetry)
            await self._obs.log_search(
                trace_id=trace_id,
                query=req.message,
                latency_ms=latency_ms,
                estimated_cost_vnd=total_cost,
                result_count=len(cards),
                failed_sources=failed_sources,
                user_id=req.user_id,
                telemetry=telemetry,
            )

            yield format_sse("telemetry", telemetry)
            yield format_sse(
                "done",
                {
                    "trace_id": trace_id,
                    "latency_ms": latency_ms,
                    "estimated_cost_vnd": total_cost,
                    "total_found": len(cards),
                    "needs_clarification": False,
                    "telemetry": telemetry,
                },
            )
        except Exception as exc:
            # Review #6: standardized SSE error event so Next.js BFF never hangs on mid-stream failure
            yield format_sse(
                "error",
                {
                    "code": "stream_error",
                    "message": str(exc) or "Internal search pipeline error",
                    "retryable": True,
                    "trace_id": trace_id,
                },
            )

    async def run_search(self, req: SearchRequest) -> SearchResponse:
        t0 = time.perf_counter()
        trace_id = self._obs.new_trace_id()
        ui_chips = [ChipType(c) for c in req.chips]
        if req.fast_mode:
            intent = self._intent_parser.parse_deterministic(
                message=req.query,
                locale=req.locale,
            )
            if ui_chips:
                intent.chips = list(dict.fromkeys([*intent.chips, *ui_chips]))
            if req.price_min is not None:
                intent.price_min = req.price_min
            if req.price_max is not None:
                intent.price_max = req.price_max
            if req.sources:
                intent.include_sources = list(req.sources)
            intent.forbid_multipack = True
            intent.require_studio_ready = True
            usage = TokenUsage(model="deterministic")
        else:
            intent, usage = await self._intent_parser.parse(
                message=req.query,
                locale=req.locale,
                ui_chips=ui_chips,
                ui_price_min=req.price_min,
                ui_price_max=req.price_max,
                ui_sources=req.sources,
            )
        if req.category:
            intent.category = req.category
        if req.gender:
            intent.gender = req.gender

        cards, relaxed, failed_sources = await self._execute_search_with_relaxation(
            intent,
            sort_by=req.sort_by,
            group_by_product=False if req.fast_mode else req.group_by_product,
            all_sources=not req.fast_mode,
        )

        if req.sort_by == "relevance" and not intent.chips:
            cards = cover_product_sources(cards, len(cards))
        start = (req.page - 1) * req.page_size
        end = start + req.page_size
        page_items = cards[start:end]
        latency_ms = int((time.perf_counter() - t0) * 1000)

        await self._obs.log_search(
            trace_id=trace_id,
            query=req.query,
            latency_ms=latency_ms,
            estimated_cost_vnd=usage.estimated_cost_vnd(),
            result_count=len(cards),
            failed_sources=failed_sources,
        )

        return SearchResponse(
            intent=intent.model_dump(mode="json"),
            items=page_items,
            total=len(cards),
            page=req.page,
            page_size=req.page_size,
            relaxed_constraints=relaxed,
            failed_sources=failed_sources,
            latency_ms=latency_ms,
        )
