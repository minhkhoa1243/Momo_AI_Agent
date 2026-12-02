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
from app.pipeline.ranking import RankingEngine
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatMessage, ChatStreamRequest
from app.schemas.intent import ClarifyQuestion
from app.schemas.product import Product, ProductSource

T = TypeVar("T", bound=BaseModel)


class ScriptedAgentLLM(LLMProvider):
    name = "gemini"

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
            return None, TokenUsage(model="gemini-agent")
        decision = self._decisions.pop(0)
        return decision, TokenUsage(input_tokens=120, output_tokens=60, model="gemini-agent")  # type: ignore[return-value]

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return None, TokenUsage(model="gemini-agent")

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
async def test_agent_runtime_multistep_db_then_web_and_save(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "agent_multi.db")
    await repo.upsert_products(
        [
            _make_product("trouser-1", "Quần tây dài nam ống côn", "bottoms", 159999, "MayBaeby"),
            _make_product("bikini-1", "Quần Degrey Bikini Bottom Race Red", "bottoms", 260000, "Degrey"),
        ]
    )
    obs = ObservabilityService(Settings(_env_file=None), repo)

    # Mock live web search returning a real t-shirt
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

    # Compute the deterministic ID that GeminiWebSearchConnector will generate, or read dynamically via a wrapper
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
                                arguments={"query": "áo thun", "category": "tops", "price_max": 200000},
                            ),
                            ToolCallRequest(
                                tool="search_catalog_db",
                                arguments={"query": "quần tây", "category": "bottoms", "price_max": 200000},
                            ),
                        ],
                        detected_locale="vi",
                    ),
                    TokenUsage(model="gemini-agent"),
                )
            if step == 2:
                # Verify bikini was filtered out of DB observations!
                assert "Bikini" not in prompt
                assert "local_brand:trouser-1" in prompt
                return (
                    AgentDecision(
                        thought="DB has trousers but 0 tops; search live web for a t-shirt.",
                        action="call_tools",
                        tool_calls=[
                            ToolCallRequest(
                                tool="search_live_web",
                                arguments={
                                    "query": "áo thun trắng nam dưới 150k",
                                    "category": "tops",
                                    "price_max": 150000,
                                },
                            )
                        ],
                        detected_locale="vi",
                    ),
                    TokenUsage(model="gemini-agent"),
                )
            # Step 3: extract the discovered web product ID from the prompt observation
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
                TokenUsage(model="gemini-agent"),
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
