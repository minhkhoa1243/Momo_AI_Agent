from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import BaseModel

from app.config import Settings
from app.main import create_app
from app.outfit.config import OutfitSettings
from app.outfit.providers.vision import OpenAIVision, build_vision
from app.providers.llm import (
    FallbackCloudLLMRouter,
    GeminiProvider,
    LLMProvider,
    LocalHeuristicProvider,
    OllamaProvider,
    OpenAIProvider,
    TokenUsage,
    build_llm_provider,
)

FAKE_TOKEN = "mock-token-for-unit-tests"
MOCK_BASE_URL = "https://mock-openai.local/v1"


class _SampleIntent(BaseModel):
    ok: bool
    category: str


class _MockOpenAIState:
    """In-memory fake OpenAI-compatible server via httpx.MockTransport (0 sockets, 0 network cost)."""

    def __init__(self, *, stream_sse: bool = True, reply_content: str = "OK") -> None:
        self.stream_sse = stream_sse
        self.reply_content = reply_content
        self.requests: list[dict[str, Any]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        self.requests.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization", ""),
                "body": body,
            }
        )

        if request.url.path.endswith("/embeddings"):
            dims = int(body.get("dimensions") or 768)
            return httpx.Response(200, json={"data": [{"embedding": [0.25] * dims}]})

        if request.url.path.endswith("/chat/completions"):
            content = self.reply_content
            if self.stream_sse:
                mid = max(1, len(content) // 2)
                lines: list[str] = []
                for piece in (content[:mid], content[mid:]):
                    if not piece:
                        continue
                    chunk = {
                        "id": "chatcmpl-mock",
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
                    }
                    lines.append(f"data: {json.dumps(chunk)}\n\n")
                final_chunk = {
                    "id": "chatcmpl-mock",
                    "object": "chat.completion.chunk",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 42, "completion_tokens": 9},
                }
                lines.append(f"data: {json.dumps(final_chunk)}\n\n")
                lines.append("data: [DONE]\n\n")
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream; charset=utf-8"},
                    content="".join(lines).encode("utf-8"),
                )
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-mock",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 7},
                },
            )

        return httpx.Response(404)


def _patch_httpx_mock(state: _MockOpenAIState):
    real_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(state.handler)

    def _factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    return patch("httpx.AsyncClient", side_effect=_factory)


def test_provider_priority_openai_over_gemini_and_heuristic():
    s_none = Settings(_env_file=None, openai_api_key="", gemini_api_key="")
    assert isinstance(build_llm_provider(s_none), LocalHeuristicProvider)

    s_both = Settings(
        _env_file=None,
        openai_api_key=FAKE_TOKEN,
        openai_base_url=MOCK_BASE_URL,
        openai_model="gpt-5.6-luna",
        gemini_api_key=FAKE_TOKEN,
    )
    provider = build_llm_provider(s_both)
    assert isinstance(provider, FallbackCloudLLMRouter)
    assert isinstance(provider.primary, OpenAIProvider)
    assert isinstance(provider.fallback, GeminiProvider)
    assert provider.name == "openai+gemini"

    s_local = Settings(_env_file=None, llm_mode="full_local", openai_api_key=FAKE_TOKEN)
    assert isinstance(build_llm_provider(s_local), OllamaProvider)


def test_openai_provider_with_fake_sse_server():
    state = _MockOpenAIState(stream_sse=True, reply_content="Xin chào MoMo")
    with _patch_httpx_mock(state):
        llm = OpenAIProvider(
            api_key=FAKE_TOKEN,
            model="gpt-5.6-luna",
            base_url=MOCK_BASE_URL,
            embedding_dimensions=768,
            timeout_seconds=10.0,
        )
        text, usage = asyncio.run(llm.generate_text("Chào bạn"))
        assert text == "Xin chào MoMo"
        assert usage.input_tokens == 42
        assert usage.output_tokens == 9
        assert usage.model == "gpt-5.6-luna"

        # Structured JSON wrapped in markdown fences
        state.reply_content = '```json\n{"ok": true, "category": "outerwear"}\n```'
        parsed, u2 = asyncio.run(llm.generate_structured("Áo khoác bomber nam", _SampleIntent))
        assert parsed is not None
        assert parsed.ok is True
        assert parsed.category == "outerwear"
        assert u2.input_tokens == 42

        # Embeddings endpoint
        vec = asyncio.run(llm.embed_text("áo khoác bomber nam"))
        assert vec is not None
        assert len(vec) == 768

    assert len(state.requests) == 3
    assert state.requests[0]["url"] == f"{MOCK_BASE_URL}/chat/completions"
    assert state.requests[0]["auth"] == f"Bearer {FAKE_TOKEN}"
    assert state.requests[0]["body"]["model"] == "gpt-5.6-luna"
    assert state.requests[0]["body"]["stream"] is True


def test_openai_provider_non_stream_json_fallback():
    state = _MockOpenAIState(stream_sse=False, reply_content='{"ok": true, "category": "shoes"}')
    with _patch_httpx_mock(state):
        llm = OpenAIProvider(
            api_key=FAKE_TOKEN,
            model="gpt-4o-mini",
            base_url=MOCK_BASE_URL,
            timeout_seconds=10.0,
        )
        parsed, usage = asyncio.run(llm.generate_structured("Giày sneaker trắng", _SampleIntent))
        assert parsed is not None
        assert parsed.category == "shoes"
        assert usage.input_tokens == 30
        assert usage.output_tokens == 7


def test_openai_vision_with_fake_server():
    vision_json = json.dumps(
        {
            "gender": "male",
            "items": [
                {
                    "category": "tops",
                    "color": "black",
                    "material": "cotton",
                    "fit": "regular",
                    "style": "casual",
                    "pattern": "solid",
                    "bbox": [0.2, 0.2, 0.8, 0.5],
                    "confidence": 0.92,
                }
            ],
        }
    )
    state = _MockOpenAIState(stream_sse=True, reply_content=vision_json)
    with _patch_httpx_mock(state):
        o_cfg = OutfitSettings(
            _env_file=None,
            vision_provider="auto",
            openai_api_key=FAKE_TOKEN,
            openai_base_url=MOCK_BASE_URL,
            openai_model="gpt-5.6-luna",
        )
        vision = build_vision(o_cfg)
        assert isinstance(vision, OpenAIVision)

        img = Image.new("RGB", (64, 64), color=(20, 20, 20))
        items = asyncio.run(vision.decompose(img, gender=None))
        assert len(items) == 1
        assert items[0].category == "tops"
        assert items[0].color == "black"
        assert items[0].gender == "male"


def test_health_reports_openai_provider(tmp_path):
    cfg = Settings(
        _env_file=None,
        app_env="local",
        local_sqlite_path=str(tmp_path / "test_openai_health.db"),
        openai_api_key=FAKE_TOKEN,
        openai_base_url=MOCK_BASE_URL,
        openai_model="gpt-5.6-luna",
        gemini_api_key="",
        supabase_url="",
        upstash_redis_rest_url="",
    )
    o_cfg = OutfitSettings(
        _env_file=None,
        storage_provider="local",
        local_data_dir=tmp_path / "outfit_data",
        vision_provider="auto",
        openai_api_key=FAKE_TOKEN,
        openai_base_url=MOCK_BASE_URL,
        openai_model="gpt-5.6-luna",
    )
    app = create_app(cfg, outfit_settings=o_cfg)
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["llm_provider"] == "openai"
        assert data["openai_enabled"] is True
        assert data["outfit"]["vision"] == "openai"


def test_fallback_cloud_router_circuit_breaker():
    class _DeadPrimary(LLMProvider):
        name = "openai"

        def __init__(self) -> None:
            self.calls = 0

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            self.calls += 1
            return None, TokenUsage(model="dead")

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            self.calls += 1
            return None, TokenUsage(model="dead")

        async def embed_text(self, text: str):
            self.calls += 1
            return None

    class _HealthyFallback(LLMProvider):
        name = "gemini"

        def __init__(self) -> None:
            self.calls = 0

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            self.calls += 1
            return response_model(ok=True, category="outerwear"), TokenUsage(model="gemini")

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            self.calls += 1
            return "OK from Gemini", TokenUsage(model="gemini")

        async def embed_text(self, text: str):
            self.calls += 1
            return [0.1] * 8

    primary = _DeadPrimary()
    fallback = _HealthyFallback()
    router = FallbackCloudLLMRouter(primary=primary, fallback=fallback, cooldown_seconds=60.0)

    # First call tries primary, fails, trips circuit breaker, and falls back to Gemini
    text1, _ = asyncio.run(router.generate_text("hello"))
    assert text1 == "OK from Gemini"
    assert primary.calls == 1
    assert fallback.calls == 1

    # Second call skips dead primary completely (0 wasted latency)
    parsed, _ = asyncio.run(router.generate_structured("bomber", _SampleIntent))
    assert parsed is not None and parsed.category == "outerwear"
    assert primary.calls == 1
    assert fallback.calls == 2

    # Embeddings also fall back cleanly
    vec = asyncio.run(router.embed_text("bomber"))
    assert vec == [0.1] * 8
