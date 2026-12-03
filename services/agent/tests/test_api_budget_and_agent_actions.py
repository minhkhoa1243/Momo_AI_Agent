from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TypeVar

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.connectors.base import BaseConnector
from app.connectors.catalog import IndexedCatalogConnector
from app.pipeline.agent_runtime import (
    INTERACTIVE_TOOLS,
    AgentDecision,
    MomoAgentRuntime,
    ToolCallRequest,
    _build_gemini_tool_declarations,
    classify_turn_mode,
)
from app.pipeline.cross_platform_eval import evaluate_cross_platform_offers
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import FallbackCloudLLMRouter, GeminiProvider, LLMProvider, LocalHeuristicProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

T = TypeVar("T", bound=BaseModel)


def _parse_sse(chunks: list[str]) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for raw in chunks:
        ev = ""
        data = ""
        for line in raw.strip().splitlines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        if ev and data:
            out.append((ev, json.loads(data)))
    return out


def _prod(
    pid: str,
    title: str,
    *,
    source: ProductSource = ProductSource.LOCAL_BRAND,
    category: str = "tops",
    price: int = 350_000,
    brand: str = "Coolmate",
    rating: float | None = 4.8,
    rating_count: int = 120,
    sold_count: int = 450,
    attributes: dict | None = None,
) -> Product:
    return Product(
        id=f"{source.value}:{pid}",
        source=source,
        external_id=pid,
        title=title,
        brand=brand,
        category=category,
        price=price,
        rating=rating,
        rating_count=rating_count,
        sold_count=sold_count,
        shop_name=f"{brand} Store",
        url=f"https://example.test/{pid}",
        images=[f"https://example.test/img/{pid}.jpg"],
        attributes=attributes or {"gender": "male"},
    )


class _DummyConnector(BaseConnector):
    def __init__(
        self,
        name: str,
        items: list[Product],
        *,
        source: ProductSource | None = None,
        active_backends: list[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.name = name
        self.source = source
        self._items = items
        self._error = error
        self.calls = 0
        if active_backends is not None:
            self.active_backends = active_backends

    @property
    def is_enabled(self) -> bool:
        return True

    async def search(self, intent: ParsedIntent, limit: int = 40) -> list[Product]:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return list(self._items[:limit])


class _ScriptedLLM(LLMProvider):
    name = "openai"

    def __init__(self, decisions: list[AgentDecision]) -> None:
        self._decisions = list(decisions)
        self.prompts: list[str] = []

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        self.prompts.append(prompt)
        if not self._decisions:
            return None, TokenUsage(model="openai-test")
        return self._decisions.pop(0), TokenUsage(input_tokens=100, output_tokens=50, model="openai-test")  # type: ignore[return-value]

    async def generate_text(self, prompt: str, system_instruction: str = "", temperature: float = 0.3):
        return None, TokenUsage(model="openai-test")

    async def embed_text(self, text: str) -> list[float] | None:
        return None


def test_api_budget_governor_transitions_from_live_first_to_db_connectors():
    gov = ApiBudgetGovernor(
        session_live_limit=2,
        session_total_limit=6,
        global_rpm_limit=5,
        rate_limit_cooldown_seconds=60,
        connector_block_cooldown_seconds=120,
    )
    sess_a = gov.session_key(conversation_id="conv-a")
    sess_b = gov.session_key(conversation_id="conv-b")

    assert gov.recommended_search_mode(sess_a) == ("live_first", "live_first")
    gov.record_api_call(sess_a, kind="live_search")
    gov.record_api_call(sess_a, kind="live_search")

    # Session A hit its live-search limit -> automatically switches to DB connectors
    mode_a, reason_a = gov.recommended_search_mode(sess_a)
    assert mode_a == "db_connectors"
    assert "session_live_budget_reached" in reason_a

    # Independent Session B is still allowed live_first while global RPM is under ceiling
    assert gov.recommended_search_mode(sess_b)[0] == "live_first"

    # Triggering 429 switches ALL sessions to db_connectors immediately
    gov.record_rate_limit("gemini", cooldown_seconds=60)
    mode_b, reason_b = gov.recommended_search_mode(sess_b)
    assert mode_b == "db_connectors"
    assert "gemini_rate_limit_cooldown" in reason_b

    # Connector 403 block cooldown
    gov.record_connector_block("tiki_live", "403 Forbidden", cooldown_seconds=120)
    assert gov.is_connector_cooled_down("tiki_live") is True
    assert gov.is_connector_cooled_down("shopify_storefront") is False


@pytest.mark.asyncio
async def test_parallel_search_live_first_dedupes_gemini_calls_and_switches_to_db_on_budget():
    gov = ApiBudgetGovernor(session_live_limit=1, global_rpm_limit=10)
    db_conn = _DummyConnector("gemini_db", [_prod("db-1", "Áo Khoác Bomber Nam", price=450_000)])
    gemini_web = _DummyConnector(
        "gemini_web_search",
        [_prod("sp-1", "Áo Khoác Bomber Nam Shopee", source=ProductSource.SHOPEE, price=399_000)],
    )
    mp_gemini_only = _DummyConnector(
        "shopee_tiktok_search",
        [_prod("tt-1", "Áo Khoác Bomber Nam TikTok", source=ProductSource.TIKTOK_SHOP, price=389_000)],
        active_backends=["gemini_grounding"],
    )

    engine = ParallelSearchEngine(
        connectors=[db_conn],
        fallback_connectors=[mp_gemini_only, gemini_web],
        cache=InMemoryTTLCache(),
        api_budget=gov,
    )
    intent = ParsedIntent(raw_query="áo khoác bomber nam", category="outerwear", keywords_vi=["áo khoác bomber"])

    # Turn 1: live_first runs 1 consolidated Gemini Grounding call (gemini_web_search), skipping duplicate Gemini-only mp
    r1 = await engine.search(intent, all_sources=True, strategy="auto", session_key="conv:1", use_cache=False)
    assert r1.strategy_used == "live_first"
    assert gemini_web.calls == 1
    assert mp_gemini_only.calls == 0
    assert db_conn.calls == 1
    assert any(p.source == ProductSource.SHOPEE for p in r1.products)

    # Turn 2 in same session: live budget (1) exhausted -> automatically switches to db_connectors (0 Gemini live calls!)
    r2 = await engine.search(intent, all_sources=True, strategy="auto", session_key="conv:1", use_cache=False)
    assert r2.strategy_used == "db_connectors"
    assert "session_live_budget_reached" in r2.budget_reason
    assert gemini_web.calls == 1  # unchanged!
    assert mp_gemini_only.calls == 0  # unchanged!
    assert db_conn.calls == 2
    assert len(r2.products) == 1


@pytest.mark.asyncio
async def test_parallel_search_429_triggers_gemini_cooldown():
    gov = ApiBudgetGovernor(session_live_limit=5, rate_limit_cooldown_seconds=90)
    db_conn = _DummyConnector("indexed_catalog", [_prod("db-1", "Áo Polo Nam", price=290_000)])
    failing_web = _DummyConnector(
        "gemini_web_search",
        [],
        error=RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"),
    )
    engine = ParallelSearchEngine(
        connectors=[db_conn],
        fallback_connectors=[failing_web],
        cache=InMemoryTTLCache(),
        api_budget=gov,
    )
    intent = ParsedIntent(raw_query="áo polo nam", category="tops", keywords_vi=["áo polo"])

    r1 = await engine.search(intent, all_sources=True, strategy="auto", session_key="conv:2", use_cache=False)
    assert "gemini_web_search" in r1.failed_sources
    assert gov.is_provider_cooled_down("gemini") is True

    # Next search automatically uses db_connectors without touching failing_web
    r2 = await engine.search(intent, all_sources=True, strategy="auto", session_key="conv:2", use_cache=False)
    assert r2.strategy_used == "db_connectors"
    assert failing_web.calls == 1


def test_cross_platform_evaluation_aggregates_ratings_reviews_and_price_savings():
    items = [
        _prod(
            "sp-1",
            "Áo Khoác Bomber Nam Đen Coolmate",
            source=ProductSource.SHOPEE,
            category="outerwear",
            price=399_000,
            rating=4.9,
            rating_count=420,
            sold_count=1800,
            attributes={"color": "black", "review_highlights": ["vải dày dặn", "form chuẩn"]},
        ),
        _prod(
            "tt-1",
            "Áo Khoác Bomber Nam Đen Coolmate",
            source=ProductSource.TIKTOK_SHOP,
            category="outerwear",
            price=369_000,
            rating=4.7,
            rating_count=180,
            sold_count=950,
            attributes={"color": "black", "review_highlights": ["giao nhanh", "đúng mô tả"]},
        ),
        _prod(
            "lz-1",
            "Áo Khoác Bomber Nam Đen Coolmate",
            source=ProductSource.LAZADA,
            category="outerwear",
            price=429_000,
            rating=4.6,
            rating_count=40,
            sold_count=120,
            attributes={"color": "black"},
        ),
    ]
    intent = ParsedIntent(raw_query="áo khoác bomber nam đen", category="outerwear", keywords_vi=["áo khoác bomber"])
    cards = RankingEngine().rank(items, intent)
    report = evaluate_cross_platform_offers(items, cards, intent)

    assert report["total_evaluated"] == 3
    assert set(report["platforms"].keys()) == {"shopee", "tiktok_shop", "lazada"}
    assert report["best_rated"]["id"] == "shopee:sp-1"
    assert report["best_value"]["id"] == "tiktok_shop:tt-1"
    assert report["most_popular"]["id"] == "shopee:sp-1"
    assert report["cross_platform_matches"]
    assert report["cross_platform_matches"][0]["savings_vnd"] == 60_000
    assert len(report["review_highlights"]) == 2
    assert "vải dày dặn" in report["summary"]


def test_ranking_general_short_syllable_collision_guard_blocks_unrelated_items():
    """General algorithmic guard (zero hardcoding): stray 2-letter Vietnamese syllables must not falsely match."""
    engine = RankingEngine()

    # Case 1: real production failure ("đồ ba beo" must NOT match "Áo Ba Lỗ Nam" via stray 2-letter "ba")
    intent_1 = ParsedIntent(
        raw_query="đồ ba beo",
        category=None,
        gender="male",
        price_min=500_000,
        price_max=1_000_000,
        keywords_vi=["ba beo", "beo"],
    )
    tank_top = _prod(
        "ss-1", "Áo Ba Lỗ Nam Under Armour Launch Singlet", category="tops", price=500_000, brand="Under Armour"
    )
    real_match = _prod("bb-1", "Áo Khoác Nam Ba Beo Streetwear", category="outerwear", price=690_000, brand="Local")
    ranked_1 = engine.rank([tank_top, real_match], intent_1)
    assert [c.id for c in ranked_1] == [real_match.id]

    # Case 2: completely different synthetic 2-letter syllable collision ("đồ da me" vs "Áo Da Bò")
    intent_2 = ParsedIntent(
        raw_query="đồ da me",
        category=None,
        gender="male",
        keywords_vi=["da me", "me"],
    )
    wrong_2 = _prod("x-1", "Áo Khoác Da Bò Nam Cao Cấp", category="outerwear", price=890_000, brand="LeatherX")
    right_2 = _prod("x-2", "Áo Khoác Da Me Nam Vintage", category="outerwear", price=650_000, brand="VintageY")
    ranked_2 = engine.rank([wrong_2, right_2], intent_2)
    assert [c.id for c in ranked_2] == [right_2.id]

    # Case 3: explicit request for "áo ba lỗ" still passes tank tops cleanly!
    intent_3 = ParsedIntent(raw_query="áo ba lỗ nam", category="tops", gender="male", keywords_vi=["áo ba lỗ"])
    ranked_3 = engine.rank([tank_top], intent_3)
    assert [c.id for c in ranked_3] == [tank_top.id]


def test_turn_mode_classifier_and_gemini_tool_gating():
    parser = IntentParser(LocalHeuristicProvider())

    m_chat = "chào bạn, cảm ơn nhé"
    assert classify_turn_mode(m_chat, parser.parse_deterministic(m_chat, "vi")) == "conversational"

    m_query = "tìm áo khoác bomber nam dưới 500k và so sánh đánh giá shopee tiktok"
    assert classify_turn_mode(m_query, parser.parse_deterministic(m_query, "vi")) == "query_only"

    m_style = "phối đồ với món này giúp mình"
    assert (
        classify_turn_mode(m_style, parser.parse_deterministic(m_style, "vi"), has_previous_products=True)
        == "query_and_interact"
    )

    m_studio = "mở Style Studio giúp mình"
    assert classify_turn_mode(m_studio, parser.parse_deterministic(m_studio, "vi")) == "query_and_interact"

    m_profile = "cập nhật chiều cao 175cm và size L"
    assert classify_turn_mode(m_profile, parser.parse_deterministic(m_profile, "vi")) == "query_and_interact"

    # Tool declarations MUST exclude all interactive/mutating tools on query_only turns
    ro_bundle = _build_gemini_tool_declarations("query_only")
    ro_names = {d.name for d in ro_bundle.function_declarations}
    assert "search_live_platforms" in ro_names
    assert "evaluate_offers_and_reviews" in ro_names
    assert "list_connector_status" in ro_names
    assert ro_names.isdisjoint(INTERACTIVE_TOOLS)

    rw_bundle = _build_gemini_tool_declarations("query_and_interact")
    rw_names = {d.name for d in rw_bundle.function_declarations}
    assert INTERACTIVE_TOOLS.issubset(rw_names)


@pytest.mark.asyncio
async def test_agent_runtime_blocks_interactive_tools_on_query_only_turn(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "gate.db")
    item = _prod("tee-1", "Áo Thun Cotton Nam Đen", price=250_000, source=ProductSource.SHOPEE)
    await repo.upsert_products([item])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
    )
    llm = _ScriptedLLM(
        [
            AgentDecision(
                action="call_tools",
                tool_calls=[
                    ToolCallRequest(tool="search_live_platforms", query="áo thun nam đen"),
                    ToolCallRequest(tool="trigger_web_action", web_action="open_style_studio", product_id=item.id),
                ],
                detected_locale="vi",
            ),
            AgentDecision(
                action="finish",
                reply="Mình tìm được mẫu áo thun nam đen 250.000đ trên Shopee.",
                selected_product_ids=[item.id],
                detected_locale="vi",
            ),
        ]
    )
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        search_engine=search,
        api_budget=ApiBudgetGovernor(),
    )
    chunks = [
        c async for c in runtime.run_stream(ChatStreamRequest(message="tìm áo thun nam đen", locale="vi"), "tr-ro")
    ]
    events = _parse_sse(chunks)

    assert not any(ev == "action" for ev, _ in events)
    telemetry = next(d for ev, d in events if ev == "telemetry")
    assert telemetry["turn_mode"] == "query_only"
    blocked_step = next(s for s in telemetry["steps"] if s["stage"] == "tool:trigger_web_action")
    assert blocked_step["error"] == "blocked_by_turn_mode"


@pytest.mark.asyncio
async def test_agent_runtime_emits_web_action_and_connector_status_on_interact_turn(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "interact.db")
    item = _prod(
        "bomber-1", "Áo Khoác Bomber Nam Đen", category="outerwear", price=490_000, source=ProductSource.SHOPEE
    )
    await repo.upsert_products([item])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    cat_conn = IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())
    search = ParallelSearchEngine(connectors=[cat_conn], cache=InMemoryTTLCache(), api_budget=ApiBudgetGovernor())
    llm = _ScriptedLLM(
        [
            AgentDecision(
                action="call_tools",
                tool_calls=[
                    ToolCallRequest(tool="search_live_platforms", query="áo khoác bomber nam"),
                    ToolCallRequest(tool="list_connector_status"),
                ],
                detected_locale="vi",
            ),
            AgentDecision(
                action="call_tools",
                tool_calls=[
                    ToolCallRequest(
                        tool="trigger_web_action",
                        web_action="open_style_studio",
                        product_id=item.id,
                        occasion="casual",
                    )
                ],
                detected_locale="vi",
            ),
            AgentDecision(
                action="finish",
                reply="Mình đã chuẩn bị mẫu áo khoác bomber đen trong Style Studio cho bạn rồi nhé!",
                selected_product_ids=[item.id],
                detected_locale="vi",
            ),
        ]
    )
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        search_engine=search,
        api_budget=ApiBudgetGovernor(),
        all_connectors=[cat_conn],
    )
    req = ChatStreamRequest(message="Tìm áo khoác bomber nam rồi mở Style Studio giúp mình", locale="vi")
    chunks = [c async for c in runtime.run_stream(req, "tr-act")]
    events = _parse_sse(chunks)

    action_ev = next(d for ev, d in events if ev == "action")
    assert action_ev["action"] == "open_style_studio"
    assert action_ev["payload"]["product"]["id"] == item.id
    assert action_ev["payload"]["auto_compose"] is True
    telemetry = next(d for ev, d in events if ev == "telemetry")
    assert telemetry["turn_mode"] == "query_and_interact"
    assert telemetry["web_actions"] == ["open_style_studio"]


@pytest.mark.asyncio
async def test_gemini_429_fails_over_cleanly_to_openai_structured_loop(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "failover.db")
    item = _prod("polo-1", "Áo Polo Nam Trắng", price=320_000)
    await repo.upsert_products([item])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    gov = ApiBudgetGovernor(rate_limit_cooldown_seconds=90)
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
        api_budget=gov,
    )

    class _RateLimitedGeminiModels:
        def generate_content(self, **kwargs):
            raise RuntimeError("ClientError: 429 RESOURCE_EXHAUSTED quota exceeded")

    fake_gemini = GeminiProvider.__new__(GeminiProvider)
    fake_gemini._client = SimpleNamespace(models=_RateLimitedGeminiModels())
    fake_gemini._model = "gemini-3.5-flash-lite"

    openai_backup = _ScriptedLLM(
        [
            AgentDecision(
                action="call_tools",
                tool_calls=[ToolCallRequest(tool="search_live_platforms", query="áo polo nam")],
                detected_locale="vi",
            ),
            AgentDecision(
                action="finish",
                reply="Mình tìm được mẫu Áo Polo Nam Trắng 320.000đ trong kho dữ liệu cho bạn nhé!",
                selected_product_ids=[item.id],
                detected_locale="vi",
            ),
        ]
    )
    router = FallbackCloudLLMRouter(primary=openai_backup, fallback=fake_gemini)
    runtime = MomoAgentRuntime(
        llm=router,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=fake_gemini,
        search_engine=search,
        api_budget=gov,
    )

    orch = AgentOrchestrator(
        intent_parser=IntentParser(llm=LocalHeuristicProvider()),
        search_engine=search,
        ranking_engine=RankingEngine(),
        repo=repo,
        llm=router,
        observability=obs,
        agent_runtime=runtime,
        api_budget=gov,
    )

    # Shopping query goes straight through AgentRuntime (NO direct_search bypass!) and fails over from Gemini 429 to OpenAI!
    chunks = [c async for c in orch.stream_chat(ChatStreamRequest(message="tìm áo polo nam", locale="vi"))]
    events = _parse_sse(chunks)
    telemetry = next(d for ev, d in events if ev == "telemetry")
    assert telemetry["pipeline_mode"] == "structured_agent_failover"
    assert telemetry["llm_provider"] == "openai"
    assert gov.is_provider_cooled_down("gemini") is True
    products_ev = next(d for ev, d in events if ev == "products")
    assert [it["id"] for it in products_ev["items"]] == [item.id]


@pytest.mark.asyncio
async def test_orchestrator_telemetry_reports_nonzero_final_score(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "score.db")
    item = _prod("tee-9", "Áo Thun Cotton Nam Đen", price=250_000)
    await repo.upsert_products([item])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    llm = LocalHeuristicProvider()
    orch = AgentOrchestrator(
        intent_parser=IntentParser(llm=llm),
        search_engine=ParallelSearchEngine(
            connectors=[IndexedCatalogConnector(repo=repo, llm=llm)],
            cache=InMemoryTTLCache(),
        ),
        ranking_engine=RankingEngine(),
        repo=repo,
        llm=llm,
        observability=obs,
        agent_runtime=None,
    )
    chunks = [c async for c in orch.stream_chat(ChatStreamRequest(message="tìm áo thun nam đen", locale="vi"))]
    events = _parse_sse(chunks)
    telemetry = next(d for ev, d in events if ev == "telemetry")
    top = telemetry["ranking_diagnostics"]["top_candidates"]
    assert top and top[0]["score"] > 0.0
    assert top[0]["relevance"] > 0.0
