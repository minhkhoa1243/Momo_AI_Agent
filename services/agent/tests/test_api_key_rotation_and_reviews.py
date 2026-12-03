from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, TypeVar

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.connectors.catalog import IndexedCatalogConnector
from app.connectors.gemini_web_search import GeminiWebSearchConnector
from app.pipeline.agent_runtime import AgentDecision, MomoAgentRuntime, ToolCallRequest
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.api_keys import ApiKeyPool, is_vertex_express_key, parse_api_keys
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import (
    GeminiProvider,
    LLMProvider,
    LocalHeuristicProvider,
    MultiProviderLLMRouter,
    TokenUsage,
    build_llm_provider,
)
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest, PreviousProductContext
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


def test_parse_api_keys_and_pool_rotation_never_leaks_secrets(monkeypatch):
    monkeypatch.setenv("TEST_KEY_2", "AQ.fakeVertexKeyTwo")
    keys = parse_api_keys("AIzaFakeOne, AIzaFakeOne\nAIzaFakeThree", env_prefixes=("TEST_KEY",))
    assert keys == ["AIzaFakeOne", "AIzaFakeThree", "AQ.fakeVertexKeyTwo"]
    assert is_vertex_express_key("AQ.fakeVertexKeyTwo") is True
    assert is_vertex_express_key("AIzaFakeOne") is False

    pool = ApiKeyPool("gemini", keys, rate_limit_cooldown_seconds=60, timeout_cooldown_seconds=20)
    assert pool.get_active_key() == "AIzaFakeOne"

    # 429 on key #1 rotates immediately to key #2
    rotated, kind = pool.mark_failed("AIzaFakeOne", RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert rotated is True and kind == "rate_limit"
    assert pool.get_active_key() == "AIzaFakeThree"
    assert pool.has_available_key() is True

    # Timeout on key #2 rotates immediately to Vertex Express key #3
    rotated2, kind2 = pool.mark_failed("AIzaFakeThree", TimeoutError("timed out"))
    assert rotated2 is True and kind2 == "timeout"
    assert pool.get_active_key() == "AQ.fakeVertexKeyTwo"
    assert pool.has_available_key() is True

    # Snapshot must NEVER contain any raw key characters
    snap = pool.snapshot()
    snap_json = json.dumps(snap)
    assert "AIzaFakeOne" not in snap_json
    assert "AQ.fakeVertexKeyTwo" not in snap_json
    assert snap["total_keys"] == 3
    assert snap["available_keys"] == 1
    assert snap["key_modes"] == ["ai_studio", "ai_studio", "vertex_express"]


def test_api_budget_keeps_live_first_while_another_google_key_is_healthy():
    pool = ApiKeyPool("gemini", ["AIzaOne", "AQ.Two"], rate_limit_cooldown_seconds=90)
    gov = ApiBudgetGovernor(global_rpm_limit=10, gemini_key_pool=pool)

    # Effective RPM scales with number of Google keys
    assert gov.effective_global_rpm_limit == 20
    assert gov.recommended_search_mode("conv:1")[0] == "live_first"

    # Key #1 hits 429 -> Key #2 is still healthy -> stays live_first!
    pool.mark_failed("AIzaOne", RuntimeError("429 RESOURCE_EXHAUSTED"))
    gov.record_rate_limit("gemini")
    assert gov.is_provider_cooled_down("gemini") is False
    assert gov.recommended_search_mode("conv:1")[0] == "live_first"

    # Once ALL keys are exhausted -> automatically switches to db_connectors
    pool.mark_failed("AQ.Two", RuntimeError("429 RESOURCE_EXHAUSTED"))
    gov.record_rate_limit("gemini")
    assert gov.is_provider_cooled_down("gemini") is True
    assert gov.recommended_search_mode("conv:1")[0] == "db_connectors"


@pytest.mark.asyncio
async def test_gemini_provider_rotates_from_ai_studio_key_to_vertex_express_key(monkeypatch):
    created_clients: list[tuple[str, bool]] = []

    def fake_build_client(api_key: str) -> Any:
        is_vx = is_vertex_express_key(api_key)
        created_clients.append((api_key, is_vx))

        class _FakeModels:
            def generate_content(self, **kwargs):
                if api_key == "AIzaRateLimited":
                    raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
                if api_key == "AQ.VertexKey" and kwargs["model"] == "gemini-3.5-flash-lite":
                    raise RuntimeError("404 NOT_FOUND: model not found on vertex")
                return SimpleNamespace(
                    text="Rotated cleanly to Vertex Express!",
                    usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
                )

        return SimpleNamespace(models=_FakeModels())

    monkeypatch.setattr("app.providers.llm.build_gemini_client", fake_build_client)
    pool = ApiKeyPool("gemini", ["AIzaRateLimited", "AQ.VertexKey"])
    provider = GeminiProvider(
        model="gemini-3.5-flash-lite",
        key_pool=pool,
        fallback_models=["gemini-2.5-flash-lite"],
    )

    text, usage = await provider.generate_text("Hello")
    assert text == "Rotated cleanly to Vertex Express!"
    assert usage.model == "gemini-2.5-flash-lite"
    assert ("AIzaRateLimited", False) in created_clients
    assert ("AQ.VertexKey", True) in created_clients
    assert pool.snapshot()["cooled_down_keys"] == 1
    assert pool.snapshot()["available_keys"] == 1


@pytest.mark.asyncio
async def test_gemini_web_search_rotates_google_keys_on_429(monkeypatch):
    def fake_build_client(api_key: str) -> Any:
        class _FakeModels:
            def generate_content(self, **kwargs):
                if api_key == "AIzaKey1":
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                payload = {
                    "products": [
                        {
                            "title": "Áo Khoác Bomber Nam Đen Coolmate",
                            "price_vnd": 450000,
                            "brand": "Coolmate",
                            "shop_name": "Coolmate Official",
                            "rating": 4.9,
                            "rating_count": 210,
                            "sold_count": 900,
                            "review_highlights": ["vải dày", "đúng form"],
                            "url": "https://shopee.vn/ao-khoac-bomber-coolmate-i.1.2",
                            "category": "outerwear",
                            "color": "black",
                            "gender": "male",
                        }
                    ]
                }
                return SimpleNamespace(text=json.dumps(payload, ensure_ascii=False), candidates=[])

        return SimpleNamespace(models=_FakeModels())

    monkeypatch.setattr("app.connectors.gemini_web_search.build_gemini_client", fake_build_client)
    pool = ApiKeyPool("gemini", ["AIzaKey1", "AQ.VertexKey2"])
    conn = GeminiWebSearchConnector(key_pool=pool, enabled=True)
    items = await conn.search(ParsedIntent(raw_query="áo khoác bomber nam", category="outerwear"), limit=5)

    assert len(items) == 1
    assert items[0].source == ProductSource.SHOPEE
    assert items[0].rating == 4.9
    assert items[0].attributes.get("review_highlights") == ["vải dày", "đúng form"]
    assert pool.snapshot()["cooled_down_keys"] == 1


def test_agent_decision_and_tool_call_coercion_accepts_openai_and_free_llm_quirks():
    """Models like OpenAI/Groq/OpenRouter often emit nested `arguments` or null lists — validation must succeed."""
    raw_json = json.dumps(
        {
            "thought": None,
            "action": "call_tool",
            "tool_calls": [
                {
                    "name": "search_live_platforms",
                    "arguments": {"query": "áo khoác nam", "price_max": 500000, "product_ids": None},
                }
            ],
            "reply": None,
            "selected_product_ids": None,
            "detected_locale": "en-US",
        }
    )
    decision = AgentDecision.model_validate_json(raw_json)
    assert decision.action == "call_tools"
    assert decision.detected_locale == "en"
    assert decision.thought == ""
    assert decision.reply == ""
    assert decision.selected_product_ids == []
    assert len(decision.tool_calls) == 1
    assert decision.tool_calls[0].tool == "search_live_platforms"
    assert decision.tool_calls[0].query == "áo khoác nam"
    assert decision.tool_calls[0].price_max == 500000
    assert decision.tool_calls[0].product_ids == []


def test_build_llm_provider_wires_free_ai_apis_into_multi_provider_router():
    cfg = Settings(
        _env_file=None,
        openai_api_key="sk-fake-1",
        groq_api_key="gsk-fake-1,gsk-fake-2",
        openrouter_api_key="sk-or-fake-1",
        cerebras_api_key="csk-fake-1",
    )
    pools: dict[str, ApiKeyPool] = {}
    llm = build_llm_provider(cfg, key_pools=pools)
    assert isinstance(llm, MultiProviderLLMRouter)
    assert [p.name for p in llm.providers] == ["openai", "groq", "cerebras", "openrouter"]
    assert pools["groq"].total_keys == 2
    assert pools["openrouter"].total_keys == 1


@pytest.mark.asyncio
async def test_agent_runtime_rotates_from_gemini_and_failing_openai_to_free_groq_provider(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "free_rot.db")
    item = Product(
        id="shopee:j1",
        source=ProductSource.SHOPEE,
        external_id="j1",
        title="Quần Jeans Nam Ống Suông Đen",
        brand="SWE",
        category="bottoms",
        price=690_000,
        rating=4.9,
        rating_count=150,
        sold_count=500,
        shop_name="SWE Official",
        url="https://shopee.vn/swe-jeans-1",
        images=["https://example.test/j1.jpg"],
        attributes={"gender": "male", "color": "black"},
    )
    await repo.upsert_products([item])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    gov = ApiBudgetGovernor(rate_limit_cooldown_seconds=90)
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
        api_budget=gov,
    )

    class _FailingProvider(LLMProvider):
        name = "openai"
        last_error = "openai(HTTPStatusError): 429 Too Many Requests"

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return None, TokenUsage(model="gpt-4o-mini")

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model="gpt-4o-mini")

        async def embed_text(self, text: str) -> list[float] | None:
            return None

    class _HealthyGroqProvider(LLMProvider):
        name = "groq"

        def __init__(self) -> None:
            self.calls = 0

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            self.calls += 1
            if self.calls == 1:
                return (
                    AgentDecision(
                        action="call_tools",
                        tool_calls=[ToolCallRequest(tool="search_live_platforms", query="quần jeans nam đen")],
                        detected_locale="vi",
                    ),
                    TokenUsage(model="llama-3.3-70b-versatile"),
                )
            return (
                AgentDecision(
                    action="finish",
                    reply="Quần Jeans Nam SWE đang đạt 4.9★ (150 đánh giá) với giá 690.000đ trên Shopee.",
                    selected_product_ids=[item.id],
                    detected_locale="vi",
                ),
                TokenUsage(model="llama-3.3-70b-versatile"),
            )

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model="llama-3.3-70b-versatile")

        async def embed_text(self, text: str) -> list[float] | None:
            return None

    fake_gemini = GeminiProvider.__new__(GeminiProvider)
    fake_gemini._key_pool = ApiKeyPool("gemini", ["AIzaDead"])
    fake_gemini._clients_by_key = {}
    fake_gemini._override_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: (_ for _ in ()).throw(RuntimeError("429 RESOURCE_EXHAUSTED"))
        )
    )
    fake_gemini._model = "gemini-3.5-flash-lite"
    fake_gemini._fallback_models = []
    fake_gemini.last_error = None

    router = MultiProviderLLMRouter([_FailingProvider(), fake_gemini, _HealthyGroqProvider()])
    runtime = MomoAgentRuntime(
        llm=router,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=fake_gemini,
        search_engine=search,
        api_budget=gov,
    )

    chunks = [
        c async for c in runtime.run_stream(ChatStreamRequest(message="tìm quần jeans nam đen", locale="vi"), "tr-groq")
    ]
    events = _parse_sse(chunks)
    telemetry = next(d for ev, d in events if ev == "telemetry")
    assert telemetry["pipeline_mode"] == "structured_agent_failover"
    assert telemetry["llm_provider"] == "groq"
    products_ev = next(d for ev, d in events if ev == "products")
    assert [it["id"] for it in products_ev["items"]] == [item.id]


@pytest.mark.asyncio
async def test_previous_products_reviews_followup_never_asks_who_are_you_shopping_for(tmp_path):
    """Reproduces the exact screenshot bug: asking 'reviews?' after seeing products must evaluate them, not clarify!"""
    repo = LocalSQLiteCatalogRepo(tmp_path / "reviews_followup.db")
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
    prev = [
        PreviousProductContext(
            id="tiki:101",
            source="tiki",
            title="Quần Âu Nam Công Sở Anton",
            brand="Anton",
            category="bottoms",
            price=368_000,
            rating=4.8,
            rating_count=240,
            sold_count=1100,
            shop_name="Anton Official",
            url="https://tiki.vn/p101",
            images=["https://example.test/101.jpg"],
            attributes={"gender": "male"},
        ),
        PreviousProductContext(
            id="local_brand:swe-1",
            source="local_brand",
            title="SWE DOUBLE WAIST JEANS",
            brand="SWE",
            category="bottoms",
            price=920_000,
            rating=None,
            rating_count=0,
            sold_count=0,
            shop_name="SWE",
            url="https://swe.vn/jeans",
            images=["https://example.test/swe.jpg"],
            attributes={"gender": "male"},
        ),
    ]
    req = ChatStreamRequest(
        message="reviews?",
        locale="en",
        previous_intent={"category": "bottoms", "gender": "male", "price_max": 2_000_000},
        previous_products=prev,
    )
    chunks = [c async for c in orch.stream_chat(req)]
    events = _parse_sse(chunks)
    names = [ev for ev, _ in events]

    assert "clarify" not in names
    reply = "".join(d["text"] for ev, d in events if ev == "token")
    assert "Quần Âu Nam Công Sở Anton" in reply
    assert "4.8★" in reply
    assert "240 reviews" in reply
    intent_ev = next(d for ev, d in events if ev == "intent")
    assert intent_ev["category"] == "bottoms"
    assert intent_ev["gender"] == "male"


@pytest.mark.asyncio
async def test_proactive_round_robin_rotates_healthy_keys_and_providers_automatically():
    # 1. ApiKeyPool proactively rotates across healthy Google AI Studio + Vertex Express keys on every call
    pool = ApiKeyPool("gemini", ["AIzaOne", "AIzaTwo", "AQ.VertexThree"])
    c1 = pool.iter_candidate_keys()
    c2 = pool.iter_candidate_keys()
    c3 = pool.iter_candidate_keys()
    c4 = pool.iter_candidate_keys()
    assert [c1[0], c2[0], c3[0], c4[0]] == ["AIzaOne", "AIzaTwo", "AQ.VertexThree", "AIzaOne"]
    assert pool.snapshot()["rotation_mode"] == "round_robin_with_cooldown"

    # 2. MultiProviderLLMRouter with auto_rotate=True spreads consecutive requests across healthy providers
    hits: list[str] = []

    class _NamedProvider(LLMProvider):
        def __init__(self, prov_name: str):
            self.name = prov_name

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return None, TokenUsage(model=self.name)

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            hits.append(self.name)
            return f"ok:{self.name}", TokenUsage(model=self.name)

        async def embed_text(self, text: str) -> list[float] | None:
            return None

    router = MultiProviderLLMRouter(
        [_NamedProvider("gemini"), _NamedProvider("groq"), _NamedProvider("cerebras")],
        auto_rotate=True,
    )
    for _ in range(4):
        txt, _ = await router.generate_text("hello")
        assert txt and txt.startswith("ok:")
    assert hits == ["gemini", "groq", "cerebras", "gemini"]


@pytest.mark.asyncio
async def test_placeholder_filter_402_cooldown_aq_ai_studio_fallback_and_serper_shopee_source(monkeypatch):
    # 1. Placeholder keys like your_key / sk-... / gsk_... / serper_key_1 are automatically dropped
    cleaned = parse_api_keys("your_gemini_key, sk-..., gsk_..., serper_key_1, AQ.RealKeySample12345678")
    assert cleaned == ["AQ.RealKeySample12345678"]

    # 2. HTTP 402 Payment Required / 410 Gone immediately triggers billing_or_gone cooldown rotation
    pool_402 = ApiKeyPool("mistral", ["key-zero-credits", "key-good-backup"])
    rot, kind = pool_402.mark_failed("key-zero-credits", RuntimeError("402 Payment Required: subscription required"))
    assert rot is True and kind == "billing_or_gone"
    assert pool_402.get_active_key() == "key-good-backup"

    # 3. Google AI Studio AQ. key rejected on vertexai=True (403 Agent Platform API disabled)
    #    automatically falls back to vertexai=False (AI Studio) and caches the working mode!
    calls: list[bool | None] = []

    def fake_build(api_key: str, *, vertexai: bool | None = None) -> Any:
        use_vx = is_vertex_express_key(api_key) if vertexai is None else vertexai
        calls.append(use_vx)

        class _Models:
            def generate_content(self, **kwargs):
                if use_vx:
                    raise RuntimeError("403 PERMISSION_DENIED: Agent Platform API has not been used in project")
                return SimpleNamespace(
                    text="AI Studio AQ OK",
                    usage_metadata=SimpleNamespace(prompt_token_count=4, candidates_token_count=3),
                )

        return SimpleNamespace(models=_Models())

    monkeypatch.setattr("app.providers.llm.build_gemini_client", fake_build)
    aq_pool = ApiKeyPool("gemini", ["AQ.AiStudioNewStyleKey12345"])
    gprov = GeminiProvider(model="gemini-3.5-flash-lite", key_pool=aq_pool)
    text, _ = await gprov.generate_text("Hi")
    assert text == "AI Studio AQ OK"
    assert True in calls and False in calls
    assert aq_pool.snapshot()["available_keys"] == 1

    # 4. Serper /shopping items wrapped in google.com/search?ibp=oshop with source="Shopee" map to SHOPEE!
    from app.connectors.serper_shopping import SerperShoppingConnector

    serper = SerperShoppingConnector(api_key="fake-serper-key")
    prods = serper.normalize_shopping_results(
        [
            {
                "title": "Áo Khoác Bomber Nam Đen Form Rộng",
                "link": "https://www.google.com/search?ibp=oshop&q=bomber",
                "source": "Shopee",
                "price": "199.000 ₫",
                "rating": 4.9,
                "ratingCount": 42,
                "imageUrl": "https://encrypted-tbn3.gstatic.com/shopping?q=tbn:123",
            }
        ],
        category_hint="outerwear",
        target_source=ProductSource.SHOPEE,
    )
    assert len(prods) == 1
    assert prods[0].source == ProductSource.SHOPEE
    assert prods[0].url.startswith("https://shopee.vn/search?keyword=")
    assert prods[0].price == 199_000
    assert prods[0].rating == 4.9
    assert prods[0].rating_count == 42


def test_google_keys_prioritized_first_and_vertex_300_credits_wired_to_premium_outfit_features():
    # 1. When VERTEX_API_KEY ($300 credits) is configured, Google is placed FIRST ahead of OpenAI & OpenRouter
    cfg = Settings(
        _env_file=None,
        openai_api_key="sk-fake-openai",
        gemini_api_keys="AQ.AiStudioKey1,AQ.AiStudioKey2",
        vertex_api_key="AQ.VertexCredits300Key",
        openrouter_api_key="sk-or-fake-1",
    )
    pools: dict[str, ApiKeyPool] = {}
    llm = build_llm_provider(cfg, key_pools=pools)
    assert isinstance(llm, MultiProviderLLMRouter)
    assert [p.name for p in llm.providers] == ["gemini", "openai", "openrouter"]
    assert llm._auto_rotate is False  # Google keys first, backups activate on cooldown!
    assert pools["gemini"].total_keys == 3

    # 2. OutfitSettings automatically wires VERTEX_API_KEY ($300 credits) to:
    #    - GeminiVision FIRST (multimodal photo decomposition)
    #    - NanoBananaRender + StudioGeneration (AI Virtual Try-On & Boutique Mannequin Photo)
    #    - ProductCutoutService (AI single-garment isolation)
    from app.outfit.config import OutfitSettings
    from app.outfit.providers.render import NanoBananaRender, build_render_chain
    from app.outfit.providers.vision import GeminiVision, build_vision

    o_cfg = OutfitSettings(
        _env_file=None,
        openai_api_key="sk-fake-openai",
        gemini_api_keys="AQ.AiStudioKey1",
        vertex_api_key="AQ.VertexCredits300Key",
    )
    assert o_cfg.all_google_api_keys == ["AQ.VertexCredits300Key", "AQ.AiStudioKey1"]
    assert o_cfg.effective_image_model == "gemini-3.1-flash-image"
    assert o_cfg.render_chain == ["nano_banana", "local"]
    assert isinstance(build_vision(o_cfg), GeminiVision)
    chain = build_render_chain(o_cfg)
    assert isinstance(chain[0], NanoBananaRender)
    assert chain[0].available() is True


def test_previous_products_followup_ignores_casual_sao_while_keeping_star_rating_queries():
    from app.pipeline.agent_runtime import is_previous_products_followup

    empty_preview = ParsedIntent(raw_query="")
    # Casual Vietnamese "sao" questions must NOT be misclassified as star-rating lookups
    for casual in (
        "này chưa được bụi lắm á, bạn thấy sao",
        "mấy mẫu này sao chưa ngầu lắm",
        "bạn thấy sao?",
    ):
        assert is_previous_products_followup(casual, empty_preview, has_previous_products=True) is False

    # Existing review/rating/comparison rules remain 100% intact
    for eval_q in (
        "đánh giá sao?",
        "mấy sao vậy?",
        "bao nhiêu sao?",
        "số sao mấy mẫu này",
        "mẫu nào 5 sao?",
        "reviews?",
        "so sánh giá",
        "cái nào tốt",
        "cái nào ok",
        "mẫu nào được",
    ):
        assert is_previous_products_followup(eval_q, empty_preview, has_previous_products=True) is True


@pytest.mark.asyncio
async def test_question_phrases_are_never_misclassified_as_brand():
    parser = IntentParser(LocalHeuristicProvider())
    for q in ("cái nào ok", "mẫu nào đẹp", "món nào tốt"):
        intent, _ = await parser.parse(q)
        assert intent.brand is None


@pytest.mark.asyncio
async def test_agent_runtime_fails_over_to_backup_cloud_llm_on_gemini_403(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "auth_failover.db")
    obs = ObservabilityService(Settings(_env_file=None), repo)
    gov = ApiBudgetGovernor(rate_limit_cooldown_seconds=90)
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
        api_budget=gov,
    )

    class _HealthyOpenRouterProvider(LLMProvider):
        name = "openrouter"

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return (
                AgentDecision(
                    action="finish",
                    reply="Đúng là mấy mẫu bomber vừa rồi hơi gọn gàng, để mình tìm thêm mẫu bomber wash bụi kiểu Mỹ cho bạn nhé!",
                    selected_product_ids=[],
                    detected_locale="vi",
                ),
                TokenUsage(model="openrouter/free"),
            )

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model="openrouter/free")

        async def embed_text(self, text: str) -> list[float] | None:
            return None

    fake_gemini = GeminiProvider.__new__(GeminiProvider)
    fake_gemini._key_pool = ApiKeyPool("gemini", ["AQ.RestrictedKey"])
    fake_gemini._clients_by_key = {}
    fake_gemini._override_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: (_ for _ in ()).throw(
                RuntimeError("403 PERMISSION_DENIED: Agent Platform API has not been used in project")
            )
        )
    )
    fake_gemini._model = "gemini-3.5-flash-lite"
    fake_gemini._fallback_models = []
    fake_gemini.last_error = None

    router = MultiProviderLLMRouter([fake_gemini, _HealthyOpenRouterProvider()])
    runtime = MomoAgentRuntime(
        llm=router,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=fake_gemini,
        search_engine=search,
        api_budget=gov,
    )

    chunks = [
        c
        async for c in runtime.run_stream(
            ChatStreamRequest(message="này chưa được bụi lắm á, bạn thấy sao", locale="vi"),
            "tr-403-failover",
        )
    ]
    events = _parse_sse(chunks)
    telemetry = next(d for ev, d in events if ev == "telemetry")
    assert telemetry["pipeline_mode"] == "structured_agent_failover"
    assert telemetry["llm_provider"] == "openrouter"
    assert telemetry["fallback_reason"] == "gemini_auth_failover:openrouter"
    reply = "".join(d["text"] for ev, d in events if ev == "token")
    assert "bụi" in reply
