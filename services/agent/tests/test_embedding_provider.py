from __future__ import annotations

import asyncio

from app.config import Settings
from app.providers.llm import (
    EmbeddingOverrideProvider,
    LLMProvider,
    LocalHeuristicProvider,
    OllamaProvider,
    OpenAIProvider,
    TokenUsage,
    build_llm_provider,
)

FAKE_TOKEN = "mock-token-for-unit-tests"


class _FakeProvider(LLMProvider):
    def __init__(self, name: str, vector: list[float] | None = None):
        self.name = name
        self.vector = vector
        self.calls: list[str] = []

    async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
        self.calls.append("structured")
        return None, TokenUsage(model=self.name)

    async def generate_text(self, prompt, system_instruction="", temperature=0.3):
        self.calls.append("text")
        return f"{self.name}-reply", TokenUsage(model=self.name)

    async def embed_text(self, text):
        self.calls.append("embed")
        return self.vector


def test_auto_keeps_chat_provider_unchanged():
    s = Settings(_env_file=None, openai_api_key=FAKE_TOKEN, embedding_provider="auto")
    assert isinstance(build_llm_provider(s), OpenAIProvider)

    s_unknown = Settings(_env_file=None, openai_api_key=FAKE_TOKEN, embedding_provider="bogus")
    assert isinstance(build_llm_provider(s_unknown), OpenAIProvider)


def test_openai_chat_with_ollama_embeddings():
    s = Settings(_env_file=None, openai_api_key=FAKE_TOKEN, embedding_provider="Ollama")
    llm = build_llm_provider(s)
    assert isinstance(llm, EmbeddingOverrideProvider)
    assert isinstance(llm.chat, OpenAIProvider)
    assert isinstance(llm.embedder, OllamaProvider)
    assert llm.name == "openai"
    assert llm.embedding_backend == "ollama"


def test_none_disables_embeddings_without_network():
    s = Settings(_env_file=None, openai_api_key=FAKE_TOKEN, embedding_provider="none")
    llm = build_llm_provider(s)
    assert llm.embedding_backend is None
    assert asyncio.run(llm.embed_text("áo thun")) is None


def test_gemini_embedder_without_key_degrades_to_none():
    s = Settings(_env_file=None, openai_api_key=FAKE_TOKEN, gemini_api_key="", embedding_provider="gemini")
    llm = build_llm_provider(s)
    assert isinstance(llm, EmbeddingOverrideProvider)
    assert llm.embedder is None
    assert llm.embedding_backend is None


def test_full_local_never_builds_cloud_embedder():
    s = Settings(
        _env_file=None,
        llm_mode="full_local",
        openai_api_key=FAKE_TOKEN,
        gemini_api_key=FAKE_TOKEN,
        embedding_provider="openai",
    )
    llm = build_llm_provider(s)
    assert isinstance(llm.chat, OllamaProvider)
    assert llm.embedder is None


def test_override_routes_chat_and_embeddings_separately():
    chat = _FakeProvider("openai", vector=None)
    embedder = _FakeProvider("gemini", vector=[0.1] * 768)
    llm = EmbeddingOverrideProvider(chat=chat, embedder=embedder)

    text, usage = asyncio.run(llm.generate_text("ping"))
    assert text == "openai-reply" and usage.model == "openai"
    vec = asyncio.run(llm.embed_text("áo khoác bomber"))
    assert vec is not None and len(vec) == 768

    assert chat.calls == ["text"]
    assert embedder.calls == ["embed"]
    assert llm.embedding_backend == "gemini"


def test_base_embedding_backend_values():
    assert LocalHeuristicProvider().embedding_backend is None
    assert OllamaProvider().embedding_backend == "ollama"
    assert OpenAIProvider(api_key=FAKE_TOKEN).embedding_backend == "openai"
