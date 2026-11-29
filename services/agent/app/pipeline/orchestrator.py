from __future__ import annotations

import json
import time
from collections.abc import AsyncGenerator
from typing import Any

from app.pipeline.intent_parser import IntentParser
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine
from app.providers.database import CatalogRepository
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import ProductCard, SearchRequest, SearchResponse


def format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


class AgentOrchestrator:
    """
    B9: End-to-end 8-step shopping agent pipeline (Overview §9):
    1. Parse intent (+ multi-turn refinement)
    2. Branch if critical info missing -> 1 clarifying question
    3. Parallel search across connectors (5s timeout, Redis cache)
    4. Relevance gate + chip-weighted ranking
    5. Try other colors within the same budget if 0 results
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
    ):
        self._intent_parser = intent_parser
        self._search = search_engine
        self._ranking = ranking_engine
        self._repo = repo
        self._llm = llm
        self._obs = observability

    async def _execute_search_with_relaxation(
        self,
        intent: ParsedIntent,
        sort_by: str = "relevance",
        group_by_product: bool = True,
    ) -> tuple[list[ProductCard], list[str], list[str]]:
        """Runs search + ranking + automatic constraint relaxation (Overview §3.5)."""
        relaxed: list[str] = []
        res = await self._search.search(intent)
        cards = self._ranking.rank(res.products, intent, sort_by=sort_by)

        # Relaxation Step 1: Drop color filter if 0 results
        failed_sources = set(res.failed_sources)
        if not cards and intent.color:
            relaxed_intent = intent.model_copy(update={"color": None})
            res = await self._search.search(relaxed_intent)
            failed_sources.update(res.failed_sources)
            cards = self._ranking.rank(res.products, relaxed_intent, sort_by=sort_by)
            if cards:
                relaxed.append(
                    f"Other colors than '{intent.color}'" if intent.locale == "en" else f"Bỏ lọc màu '{intent.color}'"
                )

        if group_by_product and cards:
            img_embeddings = {p.id: p.image_embedding for p in res.products if p.image_embedding}
            cards, groups = group_and_compare_prices(cards, image_embeddings=img_embeddings or None)
            for grp in groups:
                await self._repo.upsert_product_group(grp)

        return cards, relaxed, sorted(failed_sources)

    async def _build_summary_text(
        self,
        intent: ParsedIntent,
        cards: list[ProductCard],
        relaxed: list[str],
        failed_sources: list[str],
    ) -> tuple[str, TokenUsage]:
        if not cards:
            if intent.price_max is not None:
                return (
                    "I couldn't find a match within your budget. Would you like to change the price limit?"
                    if intent.locale == "en"
                    else "Mình chưa tìm thấy món phù hợp trong ngân sách. Bạn có muốn đổi mức giá tối đa không?",
                    TokenUsage(),
                )
            if intent.locale == "en":
                return (
                    "No matching products were found right now. Try broadening your price range or keywords.",
                    TokenUsage(),
                )
            return (
                "Hiện chưa tìm thấy món khớp hoàn toàn. Bạn thử nới khoảng giá hoặc bỏ bớt tiêu chí lọc nhé.",
                TokenUsage(),
            )

        # Optionally let Gemini craft a natural 1-2 sentence lead-in without inventing prices/URLs
        safe_facts = [
            {"title": c.title, "source": c.source.value, "price": c.price, "rating": c.rating} for c in cards[:3]
        ]
        prompt = (
            f"Write a concise 1-2 sentence shopping assistant summary in {'English' if intent.locale == 'en' else 'Vietnamese'}.\n"
            f"User query: {intent.raw_query}\n"
            f"Found total: {len(cards)} products.\n"
            f"Top 3 verified items (DO NOT alter any number): {json.dumps(safe_facts, ensure_ascii=False)}\n"
            f"Relaxed constraints: {relaxed}\n"
            f"Failed sources: {failed_sources}\n"
        )
        llm_text, usage = await self._llm.generate_text(
            prompt=prompt,
            system_instruction="Be concise, helpful, and NEVER invent prices, ratings, or links not in the verified items.",
            temperature=0.3,
        )
        if llm_text:
            return llm_text, usage

        # Deterministic clean summary fallback (local mode)
        sources = sorted({c.source.value for c in cards})
        top = cards[0]
        top_price = f"{top.price:,}đ".replace(",", ".")
        if intent.locale == "en":
            summary = (
                f"Found {len(cards)} matching items across {', '.join(sources)}. Top pick: {top.title} ({top_price})."
            )
        else:
            summary = f"Mình tìm được {len(cards)} sản phẩm phù hợp nhất từ {', '.join(sources)}. Gợi ý nổi bật: {top.title} ({top_price})."
        if relaxed:
            summary += f" (Đã tự động nới tiêu chí: {', '.join(relaxed)}.)"
        if failed_sources:
            summary += f" Lưu ý: nguồn {', '.join(failed_sources)} phản hồi chậm nên tạm bỏ qua."
        return summary, usage

    async def stream_chat(self, req: ChatStreamRequest) -> AsyncGenerator[str, None]:
        t0 = time.perf_counter()
        trace_id = self._obs.new_trace_id()
        try:
            yield format_sse(
                "status",
                {
                    "step": "parsing_intent",
                    "message": "Analyzing your request..."
                    if req.locale == "en"
                    else "Đang phân tích yêu cầu của bạn...",
                },
            )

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
            yield format_sse("intent", intent.model_dump(mode="json"))

            # Branch: ask at most 1 clarifying question when critical info is missing
            if intent.needs_clarification and intent.clarify:
                yield format_sse("clarify", intent.clarify.model_dump(mode="json"))
                latency_ms = int((time.perf_counter() - t0) * 1000)
                yield format_sse(
                    "done",
                    {
                        "trace_id": trace_id,
                        "latency_ms": latency_ms,
                        "estimated_cost_vnd": usage_intent.estimated_cost_vnd(),
                        "total_found": 0,
                        "needs_clarification": True,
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

            cards, relaxed, failed_sources = await self._execute_search_with_relaxation(intent)
            top_cards = cards[: req.limit]

            yield format_sse(
                "products",
                {
                    "items": [c.model_dump(mode="json") for c in top_cards],
                    "total": len(cards),
                    "relaxed_constraints": relaxed,
                    "failed_sources": failed_sources,
                },
            )

            summary_text, usage_summary = await self._build_summary_text(intent, cards, relaxed, failed_sources)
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
            await self._obs.log_search(
                trace_id=trace_id,
                query=req.message,
                latency_ms=latency_ms,
                estimated_cost_vnd=total_cost,
                result_count=len(cards),
                failed_sources=failed_sources,
                user_id=req.user_id,
            )

            yield format_sse(
                "done",
                {
                    "trace_id": trace_id,
                    "latency_ms": latency_ms,
                    "estimated_cost_vnd": total_cost,
                    "total_found": len(cards),
                    "needs_clarification": False,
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
            group_by_product=req.group_by_product,
        )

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
