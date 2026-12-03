from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TypeVar

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.connectors.gemini_db import GeminiDatabaseConnector
from app.connectors.gemini_web_search import GeminiWebSearchConnector
from app.pipeline.agent_runtime import AgentDecision, MomoAgentRuntime, ToolCallRequest
from app.pipeline.parallel_search import ParallelSearchResult
from app.pipeline.ranking import RankingEngine
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatMessage, ChatStreamRequest
from app.schemas.intent import ClarifyQuestion
from app.schemas.product import Product, ProductSource

T = TypeVar("T", bound=BaseModel)


class ScriptedAgentLLM(LLMProvider):
    name = "openai"

    def __init__(self, decisions: list[AgentDecision]):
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
            return None, TokenUsage(model="structured-agent")
        decision = self._decisions.pop(0)
        return decision, TokenUsage(input_tokens=120, output_tokens=60, model="structured-agent")  # type: ignore[return-value]

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return None, TokenUsage(model="structured-agent")

    async def embed_text(self, text: str) -> list[float] | None:
        return [0.1, 0.2, 0.3, 0.4]


def _parse_sse_events(chunks: list[str]) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for raw in chunks:
        ev_name = ""
        data_line = ""
        for line in raw.strip().splitlines():
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_line = line[5:].strip()
        if ev_name and data_line:
            events.append((ev_name, json.loads(data_line)))
    return events


def _make_product(pid: str, title: str, category: str, price: int, brand: str = "BrandX") -> Product:
    return Product(
        id=f"local_brand:{pid}",
        source=ProductSource.LOCAL_BRAND,
        external_id=pid,
        title=title,
        brand=brand,
        category=category,
        price=price,
        shop_name=f"{brand} Official",
        url=f"https://example.test/products/{pid}",
        images=[f"https://example.test/img/{pid}.jpg"],
    )


@pytest.mark.asyncio
async def test_agent_runtime_direct_chat_without_tools(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_chat.db")
    obs = ObservabilityService(Settings(_env_file=None), repo)
    llm = ScriptedAgentLLM(
        [
            AgentDecision(
                thought="User is asking general color styling advice, no product search needed.",
                action="finish",
                reply="Xanh rêu phối đẹp nhất với trắng kem, be, đen hoặc denim xanh nhạt nhé!",
                selected_product_ids=[],
                detected_locale="vi",
            )
        ]
    )
    runtime = MomoAgentRuntime(llm=llm, repo=repo, ranking_engine=RankingEngine(), observability=obs)

    req = ChatStreamRequest(
        message="Phối màu xanh rêu với màu gì đẹp?",
        locale="en",
        history=[ChatMessage(role="user", content="Chào bạn")],
    )
    chunks = [chunk async for chunk in runtime.run_stream(req, trace_id="trace-1")]
    events = _parse_sse_events(chunks)
    event_names = [name for name, _ in events]

    assert "products" not in event_names
    assert "token" in event_names
    tokens = "".join(data["text"] for name, data in events if name == "token")
    assert "Xanh rêu" in tokens
    done_data = next(data for name, data in events if name == "done")
    assert done_data["total_found"] == 0
    assert done_data["agent_steps"] == 0


@pytest.mark.asyncio
async def test_agent_runtime_rechecks_brand_price_and_footwear_before_rendering(tmp_path, monkeypatch):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_filters.db")
    candidates = [
        _make_product("over", "Giày sneaker Nike", "shoes", 510_000, "Nike"),
        _make_product("wipes", "Khăn giấy lau sneaker Nike", "shoes", 30_000, "Nike"),
        _make_product("wrong-brand", "Giày sneaker Adidas", "shoes", 400_000, "Adidas"),
        _make_product("valid", "Giày sneaker Nike Court", "shoes", 490_000, "Nike"),
    ]

    async def search_products(**filters):
        assert filters["category"] == "shoes"
        assert filters["brand"] == "Nike"
        assert filters["price_max"] == 500_000
        return candidates

    monkeypatch.setattr(repo, "search_products", search_products)
    llm = ScriptedAgentLLM(
        [
            AgentDecision(
                action="call_tools",
                tool_calls=[ToolCallRequest(tool="search_catalog_db", query="sneaker", price_max=700_000)],
            ),
            AgentDecision(action="finish", selected_product_ids=[p.id for p in candidates[:3]]),
        ]
    )
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=ObservabilityService(Settings(_env_file=None), repo),
    )
    req = ChatStreamRequest(message="Tìm giày sneaker Nike dưới 500k", locale="vi")
    chunks = [chunk async for chunk in runtime.run_stream(req, trace_id="trace-hard-filters")]
    products = next(data["items"] for name, data in _parse_sse_events(chunks) if name == "products")
    assert [item["id"] for item in products] == ["local_brand:valid"]


@pytest.mark.asyncio
async def test_agent_browse_exposes_more_than_the_model_shortlist(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_browse.db")
    matches = [
        _make_product(f"bomber-{index}", f"Áo khoác bomber nam mẫu {index}", "outerwear", 280_000 + index * 7_000)
        for index in range(6)
    ]
    over_budget = _make_product("over", "Áo khoác bomber nam", "outerwear", 520_000)

    async def search(*args, **kwargs):
        return ParallelSearchResult(products=[*matches, over_budget])

    llm = ScriptedAgentLLM(
        [
            AgentDecision(
                action="call_tools",
                tool_calls=[ToolCallRequest(tool="search_live_platforms", query="áo khoác bomber nam")],
            ),
            AgentDecision(action="finish", selected_product_ids=[matches[0].id]),
        ]
    )
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=ObservabilityService(Settings(_env_file=None), repo),
        search_engine=SimpleNamespace(search=search),
    )
    req = ChatStreamRequest(message="Tìm áo khoác bomber nam dưới 500k", locale="vi", limit=4)
    events = _parse_sse_events([chunk async for chunk in runtime.run_stream(req, trace_id="trace-browse")])
    products = next(data for name, data in events if name == "products")
    assert products["total"] == len(matches)
    assert len(products["items"]) == req.limit
    assert all(item["price"] <= 500_000 for item in products["items"])


@pytest.mark.asyncio
async def test_agent_runtime_multistep_db_then_web_and_save(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_multi.db")
    await repo.upsert_products(
        [
            _make_product("trouser-1", "Quần tây dài nam ống côn", "bottoms", 159999, "MayBaeby"),
            _make_product("bikini-1", "Quần Degrey Bikini Bottom Race Red", "bottoms", 260000, "Degrey"),
        ]
    )
    obs = ObservabilityService(Settings(_env_file=None), repo)

    web_payload = {
        "products": [
            {
                "title": "Áo Thun Cotton Basic Trắng Nam",
                "price_vnd": 139000,
                "brand": "Coolmate",
                "shop_name": "Coolmate Official",
                "url": "https://example.test/coolmate-tee-white",
                "image_url": "https://example.test/img/tee.jpg",
                "category": "tops",
                "color": "white",
                "gender": "male",
            }
        ]
    }
    fake_web_resp = SimpleNamespace(
        text=json.dumps(web_payload, ensure_ascii=False),
        candidates=[],
    )
    fake_web_client = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: fake_web_resp))
    gemini_web = GeminiWebSearchConnector(enabled=True, client=fake_web_client)

    class DynamicAgentLLM(ScriptedAgentLLM):
        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            self.prompts.append(prompt)
            step = len(self.prompts)
            if step == 1:
                return (
                    AgentDecision(
                        thought="Search DB for tops and bottoms under 200k each.",
                        action="call_tools",
                        tool_calls=[
                            ToolCallRequest(
                                tool="search_catalog_db",
                                query="áo thun",
                                category="tops",
                                price_max=200000,
                            ),
                            ToolCallRequest(
                                tool="search_catalog_db",
                                query="quần tây",
                                category="bottoms",
                                price_max=200000,
                            ),
                        ],
                        detected_locale="vi",
                    ),
                    TokenUsage(model="structured-agent"),
                )
            if step == 2:
                assert "Bikini" not in prompt
                assert "local_brand:trouser-1" in prompt
                return (
                    AgentDecision(
                        thought="DB has trousers but 0 tops; search live web for a t-shirt.",
                        action="call_tools",
                        tool_calls=[
                            ToolCallRequest(
                                tool="search_live_web",
                                query="áo thun trắng nam dưới 150k",
                                category="tops",
                                price_max=150000,
                            )
                        ],
                        detected_locale="vi",
                    ),
                    TokenUsage(model="structured-agent"),
                )
            web_id = ""
            for line in prompt.splitlines():
                if "Áo Thun Cotton Basic Trắng Nam" in line and "id=" in line:
                    web_id = line.split("id=", 1)[1].split(" |", 1)[0].strip()
                    break
            assert web_id
            return (
                AgentDecision(
                    thought="Now we have a complete set under 300k (139k + 159.999đ).",
                    action="finish",
                    reply="Mình ghép được set áo thun trắng (139k) + quần tây ống côn (159.999đ), tổng tầm 299k đúng ngân sách của bạn!",
                    selected_product_ids=[web_id, "local_brand:trouser-1", "hallucinated:fake-id"],
                    detected_locale="vi",
                ),
                TokenUsage(model="structured-agent"),
            )

    llm = DynamicAgentLLM([])
    gemini_db = GeminiDatabaseConnector(repo=repo, llm=llm, enabled=True)
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_db=gemini_db,
        gemini_web=gemini_web,
        max_steps=4,
    )

    req = ChatStreamRequest(message="Hãy tìm cho tôi set áo quần tầm 300k", locale="vi")
    chunks = [chunk async for chunk in runtime.run_stream(req, trace_id="trace-2")]
    events = _parse_sse_events(chunks)

    products_ev = next(data for name, data in events if name == "products")
    returned_ids = [item["id"] for item in products_ev["items"]]
    assert len(returned_ids) == 2
    assert "local_brand:trouser-1" in returned_ids
    assert "hallucinated:fake-id" not in returned_ids
    done_ev = next(data for name, data in events if name == "done")
    assert done_ev["agent_steps"] == 3


@pytest.mark.asyncio
async def test_gemini_native_function_calling_loop(tmp_path):
    """Verify native Gemini API FunctionDeclaration + Part.from_function_response multi-step flow."""
    repo = LocalSQLiteCatalogRepo(tmp_path / "gemini_native.db")
    await repo.upsert_products(
        [
            _make_product("trouser-1", "Quần tây dài nam ống côn", "bottoms", 159999, "MayBaeby"),
            _make_product("bikini-1", "Quần Degrey Bikini Bottom", "bottoms", 260000, "Degrey"),
        ]
    )
    obs = ObservabilityService(Settings(_env_file=None), repo)

    calls_seen: list[dict] = []

    class FakeGeminiModels:
        def generate_content(self, **kwargs):
            calls_seen.append(kwargs)
            turn = len(calls_seen)
            if turn == 1:
                assert kwargs["config"].tools is not None
                fc = SimpleNamespace(
                    name="search_catalog_db",
                    args={"query": "quần tây", "category": "bottoms", "price_max": 300000},
                )
                return SimpleNamespace(
                    function_calls=[fc],
                    text="",
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=30),
                )
            if turn == 2:
                fc = SimpleNamespace(name="present_products", args={"product_ids": ["local_brand:trouser-1"]})
                return SimpleNamespace(
                    function_calls=[fc],
                    text="",
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    usage_metadata=SimpleNamespace(prompt_token_count=150, candidates_token_count=20),
                )
            return SimpleNamespace(
                function_calls=[],
                text="Mình tìm được mẫu quần tây dài nam ống côn giá 159.999đ rất hợp ngân sách của bạn nhé!",
                candidates=[],
                usage_metadata=SimpleNamespace(prompt_token_count=180, candidates_token_count=40),
            )

    fake_gemini_provider = SimpleNamespace(
        name="gemini",
        _client=SimpleNamespace(models=FakeGeminiModels()),
        _model="gemini-3.5-flash-lite",
    )
    llm = ScriptedAgentLLM([])
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=fake_gemini_provider,  # type: ignore[arg-type]
        max_steps=4,
    )
    assert runtime.uses_native_gemini_fc is True

    req = ChatStreamRequest(message="Tìm quần tây nam dưới 300k", locale="vi")
    chunks = [chunk async for chunk in runtime.run_stream(req, trace_id="trace-gemini")]
    events = _parse_sse_events(chunks)

    products_ev = next(data for name, data in events if name == "products")
    assert [it["id"] for it in products_ev["items"]] == ["local_brand:trouser-1"]
    tokens = "".join(data["text"] for name, data in events if name == "token")
    assert "159.999đ" in tokens
    assert len(calls_seen) == 3


@pytest.mark.asyncio
async def test_gemini_native_loop_answers_after_time_budget_runs_out(tmp_path):
    """When the time budget runs out after tool calls, the model still gets one tool-less turn to answer
    instead of the loop ending with an empty reply (which surfaced a canned 'found N options' message)."""
    import time as _time

    repo = LocalSQLiteCatalogRepo(tmp_path / "gemini_budget.db")
    await repo.upsert_products([_make_product("trouser-1", "Quần tây dài nam ống côn", "bottoms", 159999, "MayBaeby")])
    obs = ObservabilityService(Settings(_env_file=None), repo)
    calls_seen: list[dict] = []

    class SlowGeminiModels:
        def generate_content(self, **kwargs):
            calls_seen.append(kwargs)
            if len(calls_seen) == 1:
                _time.sleep(0.2)  # burn the whole time budget on the first step
                fc = SimpleNamespace(name="search_catalog_db", args={"query": "quần tây", "category": "bottoms"})
                return SimpleNamespace(
                    function_calls=[fc],
                    text="",
                    candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                    usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=30),
                )
            # Even if the model still asks for a tool on the answer-only turn, its text must be used.
            return SimpleNamespace(
                function_calls=[SimpleNamespace(name="search_live_web", args={"query": "quần tây chống nhăn"})],
                text="Mẫu quần tây ống côn này không có thông tin chống nhăn trên trang bán.",
                candidates=[],
                usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=20),
            )

    runtime = MomoAgentRuntime(
        llm=ScriptedAgentLLM([]),
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=SimpleNamespace(  # type: ignore[arg-type]
            name="gemini", _client=SimpleNamespace(models=SlowGeminiModels()), _model="gemini-3.5-flash-lite"
        ),
        max_steps=4,
        total_timeout_seconds=0.1,
    )
    req = ChatStreamRequest(message="quần tây nam có chống nhăn không", locale="vi")
    events = _parse_sse_events([chunk async for chunk in runtime.run_stream(req, trace_id="trace-budget")])

    assert len(calls_seen) == 2
    # The answer-only turn forbids function calls (tools declared with mode=NONE).
    assert calls_seen[1]["config"].tool_config.function_calling_config.mode.value == "NONE"
    tokens = "".join(data["text"] for name, data in events if name == "token")
    assert "chống nhăn" in tokens
    assert "Mình đã tìm được" not in tokens


@pytest.mark.asyncio
async def test_agent_runtime_clarify_action(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_clarify.db")
    obs = ObservabilityService(Settings(_env_file=None), repo)
    llm = ScriptedAgentLLM(
        [
            AgentDecision(
                thought="Very broad occasion request with no gender or budget.",
                action="clarify",
                clarify=ClarifyQuestion(
                    question="Bạn tìm đồ đi tiệc cho nam hay nữ và tầm giá bao nhiêu ạ?",
                    reason="missing_gender_and_budget",
                    quick_replies=["Nam · dưới 1tr", "Nữ · dưới 1tr"],
                ),
                detected_locale="vi",
            )
        ]
    )
    runtime = MomoAgentRuntime(llm=llm, repo=repo, ranking_engine=RankingEngine(), observability=obs)
    req = ChatStreamRequest(message="tìm đồ đi tiệc", locale="vi")
    chunks = [chunk async for chunk in runtime.run_stream(req, trace_id="trace-3")]
    events = _parse_sse_events(chunks)
    event_names = [name for name, _ in events]

    assert "clarify" in event_names
    assert "products" not in event_names
    done_ev = next(data for name, data in events if name == "done")
    assert done_ev["needs_clarification"] is True


@pytest.mark.asyncio
async def test_telemetry_captures_exact_gemini_fallback_reason(tmp_path):
    from app.connectors.catalog import IndexedCatalogConnector
    from app.pipeline.intent_parser import IntentParser
    from app.pipeline.orchestrator import AgentOrchestrator
    from app.pipeline.parallel_search import ParallelSearchEngine
    from app.providers.cache import build_cache_provider
    from app.providers.llm import LocalHeuristicProvider

    repo = LocalSQLiteCatalogRepo(tmp_path / "telemetry.db")
    await repo.upsert_products([_make_product("tee-1", "Áo thun cotton basic", "tops", 149000, "Coolmate")])
    obs = ObservabilityService(Settings(_env_file=None), repo)

    class FailingGeminiModels:
        def generate_content(self, **kwargs):
            raise RuntimeError("404 NOT_FOUND: models/gemini-3.5-flash-lite is not found")

    failing_gemini = SimpleNamespace(
        name="gemini",
        _client=SimpleNamespace(models=FailingGeminiModels()),
        _model="gemini-3.5-flash-lite",
    )
    heuristic_llm = LocalHeuristicProvider()
    runtime = MomoAgentRuntime(
        llm=heuristic_llm,
        repo=repo,
        ranking_engine=RankingEngine(),
        observability=obs,
        gemini_provider=failing_gemini,  # type: ignore[arg-type]
    )
    orch = AgentOrchestrator(
        intent_parser=IntentParser(llm=heuristic_llm),
        search_engine=ParallelSearchEngine(
            connectors=[IndexedCatalogConnector(repo=repo, llm=heuristic_llm)],
            cache=build_cache_provider(Settings(_env_file=None)),
        ),
        ranking_engine=RankingEngine(),
        repo=repo,
        llm=heuristic_llm,
        observability=obs,
        agent_runtime=runtime,
    )

    req = ChatStreamRequest(message="áo nào được nhiều người mặc", locale="vi")
    chunks = [chunk async for chunk in orch.stream_chat(req)]
    events = _parse_sse_events(chunks)

    telemetry_ev = next(data for name, data in events if name == "telemetry")
    assert telemetry_ev["pipeline_mode"] == "deterministic_fallback"
    assert telemetry_ev["routing_decision"] == "agent_runtime_fallback"
    assert telemetry_ev["gemini_model"] == "gemini-3.5-flash-lite"
    assert "404 NOT_FOUND" in (telemetry_ev["fallback_reason"] or "")
    assert telemetry_ev["intent_snapshot"]["category"] == "tops"
    assert telemetry_ev["connector_stats"] and telemetry_ev["connector_stats"][0]["raw_count"] >= 1
    assert telemetry_ev["ranking_diagnostics"]["input_count"] >= 1
    assert "dropped" in telemetry_ev["ranking_diagnostics"]
    assert len(telemetry_ev["steps"]) >= 2

    last = obs.get_last_trace_summary()
    assert last is not None
    assert "404 NOT_FOUND" in (last["fallback_reason"] or "")
    assert last["routing_decision"] == "agent_runtime_fallback"
    assert last["intent_snapshot"]["category"] == "tops"
    assert last["connector_stats"]
    assert "dropped" in last["ranking_diagnostics"]
