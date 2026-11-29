from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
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
        if self.model == "local-heuristic" or self.model.startswith("ollama/"):
            return 0
        # Conservative Flash pricing: $0.30/1M input, $2.50/1M output (adjustable via env/config)
        cost_usd = (self.input_tokens / 1_000_000) * 0.30 + (self.output_tokens / 1_000_000) * 2.50
        return max(1, round(cost_usd * usd_to_vnd))


def _extract_json_block(text: str) -> str:
    """Strip markdown fences or surrounding prose to isolate a JSON object/array."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, flags=re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


class LLMProvider(ABC):
    """Provider-agnostic LLM interface supporting full_local (Ollama), hybrid, and full_cloud (Gemini)."""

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

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        """Multimodal screenshot/image + prompt -> structured Pydantic output."""
        return None, TokenUsage(model=self.name)

    @abstractmethod
    async def embed_text(self, text: str) -> list[float] | None:
        """Return a dense vector embedding for semantic search, or None in heuristic mode."""


class LocalHeuristicProvider(LLMProvider):
    """Zero-key local fallback so local dev & CI tests run deterministically without any model server."""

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


class OllamaProvider(LLMProvider):
    """
    Local on-device LLM + Multimodal Vision provider via Ollama REST API (`http://127.0.0.1:11434`).
    Supports structured JSON schema outputs, screenshot vision reasoning, embeddings, and auto-pulling models.
    """

    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "gemma3:4b",
        vision_model: str = "",
        embedding_model: str = "nomic-embed-text",
        timeout_seconds: float = 60.0,
    ):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._vision_model = vision_model.strip() or model
        self._embedding_model = embedding_model
        self._timeout = timeout_seconds

    @property
    def model_id(self) -> str:
        return f"ollama/{self._model}"

    async def list_installed_models(self) -> tuple[bool, list[str]]:
        """Check if local Ollama daemon is running and list installed model tags."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                data = resp.json()
            names = [m.get("name", "") for m in (data.get("models") or []) if m.get("name")]
            return True, names
        except Exception:
            return False, []

    async def pull_model(self, model_name: str | None = None) -> tuple[bool, str]:
        """Pull a local model through Ollama `/api/pull` (used by local app installer)."""
        target = model_name or self._model
        try:
            async with httpx.AsyncClient(timeout=600.0) as client:
                resp = await client.post(
                    f"{self._base_url}/api/pull",
                    json={"name": target, "stream": False},
                )
                resp.raise_for_status()
                payload = resp.json()
            return True, str(payload.get("status") or "pulled")
        except Exception as exc:
            return False, str(exc)

    async def _chat(
        self,
        *,
        model: str,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.1,
        json_schema: dict[str, Any] | None = None,
        images: list[bytes] | None = None,
    ) -> tuple[str | None, TokenUsage]:
        messages: list[dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        user_msg: dict[str, Any] = {"role": "user", "content": prompt}
        if images:
            user_msg["images"] = [base64.b64encode(img).decode("ascii") for img in images]
        messages.append(user_msg)

        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_schema is not None:
            body["format"] = json_schema

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(f"{self._base_url}/api/chat", json=body)
                resp.raise_for_status()
                data = resp.json()
            content = ((data.get("message") or {}).get("content") or "").strip()
            usage = TokenUsage(
                input_tokens=int(data.get("prompt_eval_count") or 0),
                output_tokens=int(data.get("eval_count") or 0),
                model=f"ollama/{model}",
            )
            return content or None, usage
        except Exception as exc:
            logger.warning("Ollama chat failed for model=%s (%s); falling back.", model, exc)
            return None, TokenUsage(model=f"ollama/{model}")

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        text, usage = await self._chat(
            model=self._model,
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            json_schema=response_model.model_json_schema(),
        )
        if not text:
            return None, usage
        try:
            return response_model.model_validate_json(_extract_json_block(text)), usage
        except Exception as exc:
            logger.warning("Ollama structured JSON validation failed: %s", exc)
            return None, usage

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return await self._chat(
            model=self._model,
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
        )

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        text, usage = await self._chat(
            model=self._vision_model,
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            json_schema=response_model.model_json_schema(),
            images=images,
        )
        if not text:
            return None, usage
        try:
            return response_model.model_validate_json(_extract_json_block(text)), usage
        except Exception as exc:
            logger.warning("Ollama vision structured JSON validation failed: %s", exc)
            return None, usage

    async def embed_text(self, text: str) -> list[float] | None:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._embedding_model, "input": text},
                )
                resp.raise_for_status()
                data = resp.json()
            embeddings = data.get("embeddings") or []
            if embeddings and isinstance(embeddings[0], list):
                return [float(x) for x in embeddings[0]]
            return None
        except Exception as exc:
            logger.debug("Ollama embedding unavailable: %s", exc)
            return None


class GeminiProvider(LLMProvider):
    """Official Google GenAI Python SDK (`google-genai`) wrapper with Pydantic Structured & Vision Outputs."""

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

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        from google.genai import types

        def _call():
            parts: list[Any] = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images]
            parts.append(prompt)
            config = types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=temperature,
            )
            return self._client.models.generate_content(
                model=self._model,
                contents=parts,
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
                return response_model.model_validate_json(_extract_json_block(response.text)), usage
            return None, usage
        except Exception as exc:
            logger.warning("Gemini vision structured generation failed: %s", exc)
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


class HybridLLMRouter(LLMProvider):
    """
    Hybrid Local + Cloud LLM Router:
    - Tries local Ollama first for fast, zero-cost calls (visual browser steps, intent, harness loops).
    - Seamlessly falls back to Gemini Cloud when Ollama is unavailable/returns None (unless Gemini is disabled).
    - Uses Gemini for embeddings when Supabase pgvector expects 768d Gemini vectors, else local Ollama embeddings.
    """

    name = "hybrid"

    def __init__(self, local: OllamaProvider, cloud: GeminiProvider | None = None):
        self.local = local
        self.cloud = cloud

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        res, usage = await self.local.generate_structured(
            prompt, response_model, system_instruction=system_instruction, temperature=temperature
        )
        if res is not None or self.cloud is None:
            return res, usage
        return await self.cloud.generate_structured(
            prompt, response_model, system_instruction=system_instruction, temperature=temperature
        )

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        res, usage = await self.local.generate_vision_structured(
            prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
        )
        if res is not None or self.cloud is None:
            return res, usage
        return await self.cloud.generate_vision_structured(
            prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
        )

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        res, usage = await self.local.generate_text(
            prompt, system_instruction=system_instruction, temperature=temperature
        )
        if res is not None or self.cloud is None:
            return res, usage
        return await self.cloud.generate_text(prompt, system_instruction=system_instruction, temperature=temperature)

    async def embed_text(self, text: str) -> list[float] | None:
        if self.cloud is not None:
            vec = await self.cloud.embed_text(text)
            if vec is not None:
                return vec
        return await self.local.embed_text(text)


def _try_build_gemini(settings: Settings) -> GeminiProvider | None:
    if not settings.uses_gemini:
        return None
    try:
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            embedding_model=settings.gemini_embedding_model,
            embedding_dimensions=settings.gemini_embedding_dimensions,
        )
    except Exception as exc:
        logger.warning("Could not initialize GeminiProvider (%s).", exc)
        return None


def _build_ollama(settings: Settings) -> OllamaProvider:
    return OllamaProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        vision_model=settings.effective_ollama_vision_model,
        embedding_model=settings.ollama_embedding_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )


def build_llm_provider(settings: Settings) -> LLMProvider:
    """
    3-mode factory respecting DISABLE_GEMINI_API:
    - full_local: OllamaProvider only (Gemini API hard-disabled)
    - hybrid: HybridLLMRouter(local=Ollama, cloud=Gemini if enabled)
    - full_cloud: GeminiProvider if enabled, else LocalHeuristicProvider
    """
    mode = settings.normalized_llm_mode
    if mode == "full_local":
        return _build_ollama(settings)

    gemini = _try_build_gemini(settings)
    if mode == "hybrid":
        return HybridLLMRouter(local=_build_ollama(settings), cloud=gemini)

    # full_cloud (default — preserves exact existing behavior & test determinism)
    return gemini if gemini is not None else LocalHeuristicProvider()


# Export json helper for tests/debugging
__all__ = [
    "GeminiProvider",
    "HybridLLMRouter",
    "LLMProvider",
    "LocalHeuristicProvider",
    "OllamaProvider",
    "TokenUsage",
    "build_llm_provider",
    "json",
]
