from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel

from app.config import Settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = "local-heuristic"

    def estimated_cost_vnd(self, usd_to_vnd: int = 26_000) -> int:
        """Estimate VND cost using Gemini Flash paid-tier rate (Overview §8 & §13.2)."""
        if self.model == "local-heuristic":
            return 0
        # Conservative Flash pricing: $0.30/1M input, $2.50/1M output (adjustable via env/config)
        cost_usd = (self.input_tokens / 1_000_000) * 0.30 + (self.output_tokens / 1_000_000) * 2.50
        return max(1, round(cost_usd * usd_to_vnd))


class LLMProvider(ABC):
    """Provider-agnostic LLM interface (Overview §8) so swapping models takes 1 config line."""

    name: str = "abstract"

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        """Return a validated Pydantic model instance + token usage, or None if unavailable."""

    @abstractmethod
    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        """Return plain generated text + token usage."""

    @abstractmethod
    async def embed_text(self, text: str) -> list[float] | None:
        """Return a dense vector embedding for semantic search, or None in heuristic mode."""


class LocalHeuristicProvider(LLMProvider):
    """Zero-key local fallback so local dev & CI tests run deterministically without paid keys."""

    name = "local-heuristic"

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        return None, TokenUsage(model=self.name)

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return None, TokenUsage(model=self.name)

    async def embed_text(self, text: str) -> list[float] | None:
        return None


class GeminiProvider(LLMProvider):
    """Official Google GenAI Python SDK (`google-genai`) wrapper with Pydantic Structured Outputs."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        embedding_model: str = "gemini-embedding-001",
        embedding_dimensions: int = 768,
    ):
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._embedding_model = embedding_model
        self._embedding_dimensions = embedding_dimensions

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        from google.genai import types

        def _call():
            config = types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=temperature,
            )
            return self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=config,
            )

        try:
            response = await asyncio.to_thread(_call)
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                input_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                output_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                model=self._model,
            )
            parsed = getattr(response, "parsed", None)
            if isinstance(parsed, response_model):
                return parsed, usage
            if response.text:
                return response_model.model_validate_json(response.text), usage
            return None, usage
        except Exception as exc:
            logger.warning("Gemini structured generation failed, falling back: %s", exc)
            return None, TokenUsage(model=self._model)

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        from google.genai import types

        def _call():
            config = types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                temperature=temperature,
            )
            return self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config=config,
            )

        try:
            response = await asyncio.to_thread(_call)
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                input_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                output_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                model=self._model,
            )
            return (response.text or "").strip() or None, usage
        except Exception as exc:
            logger.warning("Gemini text generation failed, falling back: %s", exc)
            return None, TokenUsage(model=self._model)

    async def embed_text(self, text: str) -> list[float] | None:
        from google.genai import types

        def _call():
            return self._client.models.embed_content(
                model=self._embedding_model,
                contents=text,
                config=types.EmbedContentConfig(output_dimensionality=self._embedding_dimensions),
            )

        try:
            response = await asyncio.to_thread(_call)
            embeddings = getattr(response, "embeddings", None)
            if embeddings and len(embeddings) > 0:
                return list(embeddings[0].values)
            return None
        except Exception as exc:
            logger.warning("Gemini embedding failed: %s", exc)
            return None


def build_llm_provider(settings: Settings) -> LLMProvider:
    if settings.uses_gemini:
        try:
            return GeminiProvider(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
                embedding_model=settings.gemini_embedding_model,
                embedding_dimensions=settings.gemini_embedding_dimensions,
            )
        except Exception as exc:
            logger.warning("Could not initialize GeminiProvider (%s); using local fallback.", exc)
    return LocalHeuristicProvider()
