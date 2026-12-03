from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from app.connectors.normalizers import infer_gender, normalize_color, normalize_product_images
from app.pipeline.agent_runtime import MomoAgentRuntime, classify_turn_mode, is_previous_products_followup
from app.pipeline.cross_platform_eval import evaluate_cross_platform_offers
from app.pipeline.image_search import InvalidPhoto, PhotoGarment, PhotoGarments, identify_photo
from app.pipeline.intent_parser import IntentParser, apply_profile_defaults
from app.pipeline.outfit_tools import OutfitToolsService, complementary_slots_for
from app.pipeline.parallel_search import ParallelSearchEngine, ParallelSearchResult
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.product_rag import ProductRAG
from app.pipeline.ranking import RankingEngine, build_why_recommended, cover_product_sources, dedupe_ranked_cards
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.database import CatalogRepository, normalize_vi
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.outfit import ComposeOutfitsRequest, FindAlternativesRequest, OutfitItemSpec
from app.schemas.product import Product, ProductCard, SearchRequest, SearchResponse

logger = logging.getLogger(__name__)

_OUTFIT_REQUEST_RE = re.compile(
    r"\b(?:"
    r"phoi\s+do|phoi\s+set|phoi\s+bo|phoi\s+(?:\w+\s+){0,3}voi|len\s+do|len\s+set|mix\s+do|mix\s+match|"
    r"mac\s+(?:cung|voi)\s+gi|ket\s+hop\s+voi|"
    r"(?:lam|tao|goi\s+y|len)\s+(?:cho\s+\w+\s+)?(?:giup\s+\w+\s+)?(?:\d+\s+)?(?:bo\s+|set\s+)?(?:outfit|bo\s+do|set\s+do)|"
    r"style\s+(?:this|it|them|these|that|the\b|me\b)|"
    r"how\s+to\s+style|"
    r"(?:make|build|create|put\s+together|suggest|give\s+me)\s+(?:me\s+)?(?:an?\s+|some\s+|\d+\s+)?outfits?|"
    r"outfits?\s+(?:with|for|around|ideas?|from)|"
    r"what\s+(?:to|should\s+i|can\s+i)\s+wear\s+with"
    r")\b",
    re.IGNORECASE,
)


def is_outfit_request(message: str, *, has_previous_products: bool = False) -> bool:
    """Detect when a user asks to style a product or compose a complete outfit in chat."""
    norm = normalize_vi(message)
    if _OUTFIT_REQUEST_RE.search(norm):
        return True
    if has_previous_products and re.search(r"\b(?:outfit|outfits|phoi|style|styling|mix)\b", norm):
        return True
    return False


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
        outfit_tools: OutfitToolsService | None = None,
        api_budget: ApiBudgetGovernor | None = None,
    ):
        self._intent_parser = intent_parser
        self._search = search_engine
        self._ranking = ranking_engine
        self._repo = repo
        self._llm = llm
        self._rag = ProductRAG(llm)
        self._obs = observability
        self._agent_runtime = agent_runtime
        self._outfit_tools = outfit_tools or OutfitToolsService(
            search_engine=search_engine, ranking_engine=ranking_engine
        )
        self._api_budget = api_budget
        self._bg_tasks: set[asyncio.Task[Any]] = set()

    async def _execute_search_with_relaxation(
        self,
        intent: ParsedIntent,
        sort_by: str = "relevance",
        group_by_product: bool = True,
        *,
        all_sources: bool = True,
        search_meta: dict[str, Any] | None = None,
        session_key: str = "anon",
    ) -> tuple[list[ProductCard], list[str], list[str]]:
        """Search and rank valid offers, keeping price bounds fixed on every pass."""

        async def find(
            search_intent: ParsedIntent,
        ) -> tuple[ParallelSearchResult, list[ProductCard], dict[str, Any]]:
            result = await self._search.search(
                search_intent,
                all_sources=all_sources,
                strategy="auto",
                session_key=session_key,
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
        # On cloud Supabase, never return synthetic placehold.co demo cards at all.
        real_cards = [c for c in cards if c.images and not all("placehold.co" in str(u) for u in c.images)]
        if real_cards or self._repo.name == "supabase":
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

        cards = dedupe_ranked_cards(cards)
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
                    "score": round(float(c.final_score), 3),
                    "relevance": round(float(c.relevance_score), 3),
                }
                for c in cards[:5]
            ]
            search_meta["cache_hit"] = res.cache_hit
            search_meta["strategy_used"] = res.strategy_used
            search_meta["budget_reason"] = res.budget_reason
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

    async def _search_photo_garment(
        self, item: PhotoGarment, intent: ParsedIntent, session_key: str
    ) -> tuple[list[ProductCard], list[str]]:
        cards: dict[str, ProductCard] = {}
        visual_scores: dict[str, float] = {}
        failed_sources: set[str] = set()
        attempted: set[str] = set()
        category = None if item.garmentCategory == "cardigan" else item.category
        # Keep general ranking gates for catalog safety, prices, sources and brand.
        # The photo-specific matcher above them enforces details independently of the query tier.
        rank_intent = intent.model_copy(
            update={"raw_query": item.keyword, "keywords_vi": [item.keyword], "category": category}
        )
        for tier, query in enumerate(item.search_queries()):
            if tier == 1 and (len(dedupe_ranked_cards(list(cards.values()))) >= 4 or query in attempted):
                continue
            if tier == 2 and cards:
                break
            attempted.add(query)
            # Keep searchable terms in keywords_vi too: live connectors prefer it over raw_query.
            search_intent = rank_intent.model_copy(
                update={"raw_query": query, "keywords_vi": [query], "gender": intent.gender if tier == 0 else None}
            )
            try:
                result = await self._search.search(
                    search_intent,
                    all_sources=tier == 2,
                    session_key=session_key,
                    connector_timeout_cap_seconds=5.0 if tier == 2 else 3.0,
                )
            except Exception as exc:
                logger.error(
                    "Photo product search failed (tier %d, %s): %s", tier + 1, item.garmentCategory, type(exc).__name__
                )
                failed_sources.add("photo_product_search")
                continue

            failed_sources.update(result.failed_sources)
            scores = {
                product.id: score for product in result.products if (score := item.product_match(product)) is not None
            }
            ranked = self._ranking.rank(
                [product for product in result.products if product.id in scores],
                rank_intent,
                relevance_threshold=0.10,
            )
            real_cards = [card for card in ranked if any("placehold.co" not in url for url in card.images)]
            if self._repo.name == "supabase":
                ranked = real_cards
            for card in ranked:
                score = card.final_score + scores[card.id] / 10
                if score > visual_scores.get(card.id, -1):
                    cards[card.id] = card
                    visual_scores[card.id] = score
            logger.info(
                "Photo search tier %d (%s): %d candidates, %d valid, failed sources=%s",
                tier + 1,
                item.garmentCategory,
                len(result.products),
                len(ranked),
                result.failed_sources,
            )

        ranked = sorted(cards.values(), key=lambda card: visual_scores[card.id], reverse=True)
        if any(any("placehold.co" not in url for url in card.images) for card in ranked):
            ranked = [
                card for card in ranked if not card.images or any("placehold.co" not in url for url in card.images)
            ]
        return dedupe_ranked_cards(ranked), sorted(failed_sources)

    async def _stream_photo_search(
        self, req: ChatStreamRequest, trace_id: str, started: float
    ) -> AsyncGenerator[str, None]:
        en = req.locale == "en"
        yield format_sse("status", {"step": "analyzing_image"})
        try:
            photo, usage = await identify_photo(self._llm, req.image_data or "", req.message, req.locale)
        except InvalidPhoto as exc:
            logger.info("Invalid photo in trace %s: %s", trace_id, exc)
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
        except Exception as exc:
            logger.warning("Photo analysis failed via %s (%s)", self._llm.name, type(exc).__name__)
            photo, usage = None, TokenUsage()

        text_fallback = photo is None
        if text_fallback:
            logger.warning("No valid photo analysis returned by %s for trace %s", self._llm.name, trace_id)
            if hint := PhotoGarment.from_hint(req.message, req.locale):
                photo = PhotoGarments(items=[hint])

        if photo is None:
            yield format_sse(
                "error",
                {
                    "code": "IMAGE_SEARCH_UNAVAILABLE",
                    "message": "I couldn't analyze the photo. Try again or give the item's type and color so I can search by description."
                    if en
                    else "Chưa phân tích được ảnh. Bạn thử lại hoặc nhập loại và màu của món đồ để tìm theo mô tả nhé.",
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

            session_key = ApiBudgetGovernor.session_key(req.conversation_id, req.user_id)

            async def find(item: PhotoGarment):
                brand = filters.brand
                if not brand and (visible_brand := item.visible_brand()):
                    detected = self._intent_parser.parse_deterministic(visible_brand, req.locale)
                    try:
                        brand = (
                            await asyncio.wait_for(
                                self._intent_parser.resolve_brand(visible_brand, detected), timeout=2
                            )
                            or visible_brand
                        )
                    except Exception as exc:
                        logger.info("Photo brand lookup failed (%s)", type(exc).__name__)
                        brand = visible_brand
                intent = ParsedIntent(
                    raw_query=item.keyword,
                    locale=req.locale,
                    category=item.category,
                    keywords_vi=[item.keyword],
                    color=normalize_color(item.primaryColor),
                    gender=filters.gender,
                    brand=brand,
                    price_min=max(min_prices, default=None),
                    price_max=min(max_prices, default=None),
                    chips=[*filters.chips, *req.chips],
                    include_sources=req.sources or filters.include_sources,
                    exclude_sources=filters.exclude_sources,
                    exclude_colors=filters.exclude_colors,
                )
                intent = apply_profile_defaults(intent, req.profile)
                result = await self._search_photo_garment(item, intent, session_key)
                if not brand or result[0]:
                    return intent, result, None
                fallback_intent = intent.model_copy(update={"brand": None})
                alternatives, failed = await self._search_photo_garment(item, fallback_intent, session_key)
                return fallback_intent, (alternatives, [*result[1], *failed]), brand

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
                        "relaxed_constraints": [],
                        "failed_sources": list(dict.fromkeys(entry for _, (_, failed), _ in found for entry in failed)),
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
            if text_fallback:
                summary = (
                    f"I couldn't analyze the photo. I searched for {labels} using your message."
                    if en
                    else f"Mình chưa phân tích được ảnh. Mình tìm {labels} theo mô tả bạn nhập."
                )
                if not cards:
                    summary += " No suitable products were found." if en else " Chưa tìm được sản phẩm phù hợp."
            elif not cards:
                summary += (
                    " Try a clearer crop or add the garment name in your message."
                    if en
                    else " Bạn thử cắt ảnh rõ món đồ hoặc thêm tên món đồ vào tin nhắn nhé."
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
            list(dict.fromkeys(entry for _, (_, failed), _ in found for entry in failed)) if photo.items else []
        )
        photo_telemetry = {
            "trace_id": trace_id,
            "query": req.message or "[photo_search]",
            "locale": req.locale,
            "pipeline_mode": "photo_search",
            "routing_decision": "photo_search",
            "llm_provider": self._llm.name,
            "gemini_model": None,
            "fallback_reason": "photo_analysis_unavailable" if text_fallback else None,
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

    async def _stream_outfit_compose(
        self,
        req: ChatStreamRequest,
        intent: ParsedIntent,
        trace_id: str,
        t0: float,
        routing_decision: str,
        fallback_reason: str | None,
    ) -> AsyncGenerator[str, None]:
        """Deterministic outfit composition around an optional previous chat product (works offline & on LLM fallback)."""
        locale = intent.locale
        en = locale == "en"
        yield format_sse(
            "status",
            {
                "step": "tool:compose_outfit",
                "message": "Composing outfit combinations..." if en else "Đang phối bộ trang phục phù hợp...",
            },
        )

        # Pick anchor item from recently shown products if available
        anchor_product: Product | None = None
        if req.previous_products:
            msg_norm = normalize_vi(req.message)
            picked_idx = 0
            m_num = re.search(r"(?:#|so\s*|thu\s*)(\d+)\b", msg_norm)
            if m_num:
                idx_val = int(m_num.group(1)) - 1
                if 0 <= idx_val < len(req.previous_products):
                    picked_idx = idx_val
            elif any(w in msg_norm for w in ("thu hai", "second", "2nd")) and len(req.previous_products) >= 2:
                picked_idx = 1
            elif any(w in msg_norm for w in ("thu ba", "third", "3rd")) and len(req.previous_products) >= 3:
                picked_idx = 2
            anchor_product = req.previous_products[picked_idx].to_product()

        slots = complementary_slots_for(anchor_product.category if anchor_product else None)
        occasion = intent.occasion or "casual"
        gender = intent.gender
        if gender is None and anchor_product is not None:
            ag = infer_gender(
                anchor_product.title,
                default=str(anchor_product.attributes.get("gender") or "unisex"),
            )
            if ag in {"male", "female"}:
                gender = ag
        if gender is None and req.previous_intent:
            prev_g = str(req.previous_intent.get("gender") or "").strip().lower()
            if prev_g in {"male", "female"}:
                gender = prev_g
        if gender is None and req.profile and req.profile.gender:
            gender = req.profile.gender

        budget_max = intent.price_max or req.price_max
        slot_budget = int(budget_max * 0.75) if (budget_max and len(slots) >= 2) else budget_max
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
        card_by_id: dict[str, ProductCard] = {}
        now = datetime.now(UTC)
        if anchor_product is not None:
            fetched = (
                anchor_product.fetched_at
                if anchor_product.fetched_at.tzinfo
                else anchor_product.fetched_at.replace(tzinfo=UTC)
            )
            card_by_id[anchor_product.id] = ProductCard(
                id=anchor_product.id,
                source=anchor_product.source,
                external_id=anchor_product.external_id,
                title=anchor_product.title,
                brand=anchor_product.brand,
                category=anchor_product.category,
                price=anchor_product.price,
                original_price=anchor_product.original_price,
                currency=anchor_product.currency,
                rating=anchor_product.rating,
                rating_count=anchor_product.rating_count,
                sold_count=anchor_product.sold_count,
                shop_name=anchor_product.shop_name,
                shop_badge=anchor_product.shop_badge,
                url=anchor_product.url,
                affiliate_url=anchor_product.affiliate_url,
                images=normalize_product_images(anchor_product.images),
                attributes=anchor_product.attributes,
                why_recommended=build_why_recommended(anchor_product, intent),
                relevance_score=1.0,
                final_score=1.0,
                fetched_at=fetched,
                updated_minutes_ago=max(0, int((now - fetched).total_seconds() // 60)),
            )
        for slot, resp in zip(slots, alt_resps, strict=False):
            if isinstance(resp, BaseException):
                continue
            candidate_slots[slot] = resp.candidates
            for cand in resp.candidates:
                if cand.product is not None:
                    card_by_id[cand.product.id] = cand.product

        composed = self._outfit_tools.compose_outfits(
            ComposeOutfitsRequest(
                locked_items=locked_items,
                candidate_slots=candidate_slots,
                occasion=occasion,
                budget_max=budget_max,
                num_combos=3,
            )
        )

        # Collect unique cards from top outfits (best combo first, plus alternative swaps up to req.limit)
        outfit_cards: list[ProductCard] = []
        seen_card_ids: set[str] = set()
        for combo in composed.combos:
            for item in combo.items:
                if item.product_id and item.product_id in card_by_id and item.product_id not in seen_card_ids:
                    seen_card_ids.add(item.product_id)
                    outfit_cards.append(card_by_id[item.product_id])
                    if len(outfit_cards) >= req.limit:
                        break
            if len(outfit_cards) >= req.limit:
                break

        intent_out = intent.model_copy(
            update={
                "category": None,
                "gender": gender,
                "occasion": occasion,
                "is_conversational": False,
                "needs_clarification": False,
                "clarify": None,
            }
        )
        yield format_sse("intent", intent_out.model_dump(mode="json"))

        if outfit_cards:
            yield format_sse(
                "products",
                {
                    "items": [c.model_dump(mode="json") for c in outfit_cards],
                    "total": len(outfit_cards),
                    "relaxed_constraints": [],
                    "failed_sources": [],
                },
            )

        if composed.combos:
            lines: list[str] = []
            if anchor_product is not None:
                lines.append(
                    f"Here are {len(composed.combos)} outfit combinations styled around **{anchor_product.title}**:"
                    if en
                    else f"Mình đã phối {len(composed.combos)} bộ trang phục xoay quanh **{anchor_product.title}**:"
                )
            else:
                lines.append(
                    f"Here are {len(composed.combos)} outfit combinations from verified items:"
                    if en
                    else f"Mình đã phối {len(composed.combos)} bộ trang phục từ kho sản phẩm thật:"
                )
            for idx, combo in enumerate(composed.combos[:2], start=1):
                lines.append(f"\n**Outfit {idx}** ({combo.reason})")
                for it in combo.items:
                    price_fmt = f"{it.price:,}đ".replace(",", ".") if it.price else ""
                    tag = (" [chosen item]" if en else " [món bạn chọn]") if it.locked else ""
                    lines.append(
                        f"- {it.slot.capitalize()}: {it.title}{tag}" + (f" — {price_fmt}" if price_fmt else "")
                    )
            summary_text = "\n".join(lines)
        else:
            summary_text = (
                "I couldn't find enough matching pieces in stock to complete this outfit yet. Try adjusting your budget or occasion."
                if en
                else "Chưa đủ món phù hợp trong kho để ghép trọn bộ outfit này. Bạn thử nới ngân sách hoặc đổi dịp mặc nhé!"
            )

        words = summary_text.split(" ")
        for idx in range(0, len(words), 6):
            piece = " ".join(words[idx : idx + 6])
            if idx + 6 < len(words):
                piece += " "
            yield format_sse("token", {"text": piece})

        latency_ms = int((time.perf_counter() - t0) * 1000)
        telemetry = {
            "trace_id": trace_id,
            "query": req.message,
            "locale": locale,
            "pipeline_mode": "outfit_compose",
            "routing_decision": routing_decision,
            "llm_provider": self._llm.name,
            "fallback_reason": fallback_reason,
            "latency_ms": latency_ms,
            "result_count": len(outfit_cards),
            "failed_sources": [],
            "steps": [
                {
                    "step": 1,
                    "stage": "outfit_compose",
                    "result_count": len(outfit_cards),
                    "latency_ms": latency_ms,
                    "error": None,
                }
            ],
        }
        self._obs.record_trace(telemetry)
        yield format_sse("telemetry", telemetry)
        yield format_sse(
            "done",
            {
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "estimated_cost_vnd": 0.0,
                "total_found": len(outfit_cards),
                "needs_clarification": False,
                "telemetry": telemetry,
            },
        )

    async def _stream_previous_products_review(
        self,
        req: ChatStreamRequest,
        preview_intent: ParsedIntent,
        trace_id: str,
        t0: float,
        routing_decision: str,
        fallback_reason: str | None,
    ) -> AsyncGenerator[str, None]:
        """Evaluate ratings, reviews, sales & prices of previously shown chat products (works offline & on LLM fallback)."""
        locale = preview_intent.locale
        en = locale == "en"
        yield format_sse(
            "status",
            {
                "step": "tool:evaluate_offers_and_reviews",
                "message": "Evaluating ratings, reviews & prices..."
                if en
                else "Đang tổng hợp đánh giá, lượt mua & so sánh giá...",
            },
        )
        prev_products = [pp.to_product() for pp in req.previous_products]
        eval_report = evaluate_cross_platform_offers(prev_products, intent=preview_intent)

        # Preserve prior search scope so subsequent follow-ups never lose category/gender/budget
        prev_ctx = req.previous_intent or {}
        intent_out = preview_intent.model_copy(
            update={
                "category": prev_ctx.get("category") or preview_intent.category,
                "gender": prev_ctx.get("gender") or preview_intent.gender,
                "brand": prev_ctx.get("brand") or preview_intent.brand,
                "price_min": prev_ctx.get("price_min")
                if prev_ctx.get("price_min") is not None
                else preview_intent.price_min,
                "price_max": prev_ctx.get("price_max")
                if prev_ctx.get("price_max") is not None
                else preview_intent.price_max,
                "is_conversational": False,
                "needs_clarification": False,
                "clarify": None,
            }
        )
        yield format_sse("intent", intent_out.model_dump(mode="json"))

        lines: list[str] = [
            f"Here is the verified rating & review breakdown for the {len(prev_products)} item(s) shown above:"
            if en
            else f"Dưới đây là tổng hợp đánh giá & lượt bán thực tế của {len(prev_products)} sản phẩm vừa hiển thị:"
        ]
        rated_count = 0
        for idx, p in enumerate(prev_products[:8], start=1):
            price_fmt = f"{p.price:,}đ".replace(",", ".") if p.price else ""
            src_label = p.source.value.replace("_", " ").title()
            if p.rating is not None:
                rated_count += 1
                rev_txt = (
                    f"{p.rating:.1f}★ ({p.rating_count:,} reviews)"
                    if en
                    else f"{p.rating:.1f}★ ({p.rating_count:,} đánh giá)"
                )
            else:
                rev_txt = "no published store rating yet" if en else "cửa hàng chưa công khai số sao"
            sold_txt = (
                (f" · {p.sold_count:,} sold" if en else f" · đã bán {p.sold_count:,}") if p.sold_count > 0 else ""
            )
            hl_raw = p.attributes.get("review_highlights")
            hl_txt = (
                " — " + "; ".join(str(x).strip() for x in hl_raw if str(x).strip())[:140]
                if isinstance(hl_raw, list) and hl_raw
                else ""
            )
            lines.append(f"{idx}. **{p.title}** ({src_label} · {price_fmt}) — {rev_txt}{sold_txt}{hl_txt}")

        if eval_report.get("best_rated"):
            br = eval_report["best_rated"]
            lines.append(
                f"\nTop rated pick: **{br['title']}** ({br['rating']}★ from {br['rating_count']:,} reviews, {br['price']:,}đ)."
                if en
                else f"\nĐánh giá cao nhất: **{br['title']}** ({br['rating']}★ / {br['rating_count']:,} lượt, {br['price']:,}đ)."
            )
        if eval_report.get("best_value"):
            bv = eval_report["best_value"]
            lines.append(
                f"Lowest price: **{bv['title']}** ({bv['price']:,}đ on {bv['source']})."
                if en
                else f"Giá tốt nhất: **{bv['title']}** ({bv['price']:,}đ trên {bv['source']})."
            )
        if rated_count == 0:
            lines.append(
                "\nNote: Direct local-brand storefronts often don't publish star ratings in their public feed. "
                "Ask me to search Shopee/Tiki/TikTok Shop for a specific model name if you'd like marketplace buyer reviews!"
                if en
                else "\nLưu ý: Một số website local brand chưa công khai đánh giá sao trên dữ liệu công khai. "
                "Bạn có thể nhắn tên mẫu cụ thể để mình tìm thêm review trên Shopee/Tiki/TikTok Shop nhé!"
            )

        summary_text = "\n".join(lines)
        words = summary_text.split(" ")
        for idx in range(0, len(words), 6):
            piece = " ".join(words[idx : idx + 6])
            if idx + 6 < len(words):
                piece += " "
            yield format_sse("token", {"text": piece})

        latency_ms = int((time.perf_counter() - t0) * 1000)
        telemetry = {
            "trace_id": trace_id,
            "query": req.message,
            "locale": locale,
            "pipeline_mode": "previous_products_eval",
            "turn_mode": "query_only",
            "routing_decision": routing_decision,
            "llm_provider": self._llm.name,
            "fallback_reason": fallback_reason,
            "latency_ms": latency_ms,
            "result_count": len(prev_products),
            "failed_sources": [],
            "steps": [
                {
                    "step": 1,
                    "stage": "evaluate_previous_products",
                    "result_count": len(prev_products),
                    "latency_ms": latency_ms,
                    "error": None,
                }
            ],
        }
        self._obs.record_trace(telemetry)
        yield format_sse("telemetry", telemetry)
        yield format_sse(
            "done",
            {
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "estimated_cost_vnd": 0.0,
                "total_found": len(prev_products),
                "needs_clarification": False,
                "telemetry": telemetry,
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
            outfit_req = is_outfit_request(req.message, has_previous_products=bool(req.previous_products))
            session_key = ApiBudgetGovernor.session_key(req.conversation_id, req.user_id)
            runtime = self._agent_runtime
            if runtime is not None and runtime.is_enabled:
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

            if outfit_req:
                outfit_intent = self._intent_parser.parse_deterministic(
                    req.message, req.locale, req.previous_intent, req.profile
                )
                async for event in self._stream_outfit_compose(
                    req,
                    outfit_intent,
                    trace_id,
                    t0,
                    routing_decision="outfit_compose",
                    fallback_reason=fallback_reason,
                ):
                    yield event
                return

            if req.previous_products:
                prev_check_intent = self._intent_parser.parse_deterministic(
                    req.message, req.locale, req.previous_intent, req.profile
                )
                if is_previous_products_followup(req.message, prev_check_intent, has_previous_products=True):
                    async for event in self._stream_previous_products_review(
                        req,
                        prev_check_intent,
                        trace_id,
                        t0,
                        routing_decision=routing_decision,
                        fallback_reason=fallback_reason,
                    ):
                        yield event
                    return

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
                session_key=session_key,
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
            turn_mode = classify_turn_mode(req.message, intent, has_previous_products=bool(req.previous_products))
            telemetry = {
                "trace_id": trace_id,
                "query": req.message,
                "locale": intent.locale,
                "pipeline_mode": "deterministic_fallback",
                "turn_mode": turn_mode,
                "routing_decision": routing_decision,
                "api_budget": {
                    "mode_used": search_meta.get("strategy_used", "live_first"),
                    "reason": search_meta.get("budget_reason", "live_first"),
                    **(self._api_budget.snapshot(session_key) if self._api_budget is not None else {}),
                },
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
                intent.price_min = max(req.price_min, intent.price_min or 0)
            if req.price_max is not None:
                intent.price_max = (
                    min(req.price_max, intent.price_max) if intent.price_max is not None else req.price_max
                )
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

        search_meta: dict[str, Any] = {}
        cards, relaxed, failed_sources = await self._execute_search_with_relaxation(
            intent,
            sort_by=req.sort_by,
            group_by_product=False if req.fast_mode else req.group_by_product,
            all_sources=not req.fast_mode,
            search_meta=search_meta,
        )

        if req.sort_by == "relevance" and not intent.chips:
            cards = cover_product_sources(cards, len(cards))
        start = (req.page - 1) * req.page_size
        end = start + req.page_size
        page_items = cards[start:end]
        latency_ms = int((time.perf_counter() - t0) * 1000)

        telemetry = {
            "component": "search",
            "trace_id": trace_id,
            "query": req.query,
            "locale": intent.locale,
            "pipeline_mode": "search_fast_mode" if req.fast_mode else "search_api",
            "routing_decision": "fast_mode" if req.fast_mode else "full_search",
            "cache_hit": search_meta.get("cache_hit", False),
            "llm_provider": self._llm.name,
            "api_budget": {
                "mode_used": search_meta.get("strategy_used", "live_first"),
                "reason": search_meta.get("budget_reason", "live_first"),
            },
            "intent_snapshot": _intent_snapshot(intent),
            "connector_stats": search_meta.get("connector_stats", []),
            "ranking_diagnostics": search_meta.get("ranking_diagnostics", {}),
            "latency_ms": latency_ms,
            "result_count": len(cards),
            "failed_sources": failed_sources,
            "relaxed_constraints": relaxed,
            "estimated_cost_vnd": usage.estimated_cost_vnd(),
            "steps": [
                {
                    "step": 1,
                    "stage": "parallel_search_and_rank",
                    "result_count": len(cards),
                    "latency_ms": latency_ms,
                    "error": f"failed_sources={failed_sources}" if failed_sources else None,
                }
            ],
        }
        if hasattr(self._obs, "record_trace"):
            self._obs.record_trace(telemetry)

        await self._obs.log_search(
            trace_id=trace_id,
            query=req.query,
            latency_ms=latency_ms,
            estimated_cost_vnd=usage.estimated_cost_vnd(),
            result_count=len(cards),
            failed_sources=failed_sources,
            telemetry=telemetry,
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
