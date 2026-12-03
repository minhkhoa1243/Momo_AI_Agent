from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from app.config import Settings
from app.providers.api_keys import ApiKeyPool, build_gemini_client, is_vertex_express_key, should_retry_aq_in_ai_studio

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


def _vision_image_mime(image: bytes) -> str:
    return "image/jpeg" if image.startswith(b"\xff\xd8\xff") else "image/png"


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

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        """Stream text chunks as they arrive (falls back to single generate_text call)."""
        text, _ = await self.generate_text(
            prompt,
            system_instruction=system_instruction,
            temperature=temperature,
        )
        if text:
            yield text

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

    @property
    def embedding_backend(self) -> str | None:
        """Which real embedding backend `embed_text` uses (gemini/openai/ollama), or None if it never embeds."""
        return self.name if self.name in {"gemini", "openai", "ollama"} else None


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
    """
    Official Google GenAI Python SDK (`google-genai`) wrapper with:
    - Automatic rotation across multiple Google API keys (both AI Studio `AIza...` and Vertex Express `AQ....`)
    - Per-key cooldown on 429 / quota / timeout / auth / 5xx errors
    - Automatic model fallback on 404 NOT_FOUND across configured Gemini fallback models
    """

    name = "gemini"

    def __init__(
        self,
        api_key: str = "",
        model: str = "gemini-3.5-flash-lite",
        embedding_model: str = "gemini-embedding-001",
        embedding_dimensions: int = 768,
        *,
        key_pool: ApiKeyPool | None = None,
        fallback_models: list[str] | None = None,
    ):
        self._key_pool = key_pool if key_pool is not None else ApiKeyPool("gemini", [api_key] if api_key else [])
        self._clients_by_key: dict[str, Any] = {}
        self._key_vertex_mode: dict[str, bool] = {}
        self._override_client: Any | None = None
        self._model = model
        self._fallback_models = list(
            fallback_models if fallback_models is not None else ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
        )
        self._embedding_model = embedding_model
        self._embedding_dimensions = embedding_dimensions
        self._embed_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._embed_cache_max = 256
        self.last_error: str | None = None
        # Warm initial client eagerly when an API key is provided so invalid SDK setup surfaces early.
        initial_key = self._key_pool.get_active_key(allow_fallback_when_all_cooled=True)
        if initial_key:
            self._clients_by_key[initial_key] = build_gemini_client(initial_key)

    @property
    def key_pool(self) -> ApiKeyPool:
        return self._key_pool

    @property
    def _client(self) -> Any:
        override = getattr(self, "_override_client", None)
        if override is not None:
            return override
        key = self._key_pool.get_active_key(allow_fallback_when_all_cooled=True)
        if not key:
            raise RuntimeError("No Gemini/Google API key configured.")
        return self._client_for_key(key)

    @_client.setter
    def _client(self, value: Any) -> None:
        self._override_client = value

    def _client_for_key(self, key: str, *, force_ai_studio: bool = False) -> Any:
        cache = getattr(self, "_clients_by_key", None)
        if cache is None:
            cache = {}
            self._clients_by_key = cache
        modes = getattr(self, "_key_vertex_mode", None)
        if modes is None:
            modes = {}
            self._key_vertex_mode = modes
        if force_ai_studio:
            modes[key] = False
            client = build_gemini_client(key, vertexai=False)
            cache[key] = client
            return client
        client = cache.get(key)
        if client is None:
            use_vertex = modes.get(key, is_vertex_express_key(key))
            modes[key] = use_vertex
            client = build_gemini_client(key, vertexai=use_vertex) if not use_vertex else build_gemini_client(key)
            cache[key] = client
        return client

    def _can_fallback_aq_to_ai_studio(self, key: str, exc: BaseException) -> bool:
        modes = getattr(self, "_key_vertex_mode", {})
        return modes.get(key, is_vertex_express_key(key)) and should_retry_aq_in_ai_studio(key, exc)

    def _candidate_models(self) -> list[str]:
        out = [self._model]
        fallbacks = getattr(self, "_fallback_models", None)
        if fallbacks is None:
            fallbacks = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-flash"]
        elif "gemini-3.5-flash-lite" not in out and "gemini-3.5-flash-lite" not in fallbacks:
            fallbacks = ["gemini-3.5-flash-lite", *fallbacks]
        for m in fallbacks:
            if m and m not in out:
                out.append(m)
        return out

    def _generate_sync_on_client(self, client: Any, contents: Any, config: Any) -> tuple[Any, str]:
        last_404: Exception | None = None
        for idx, cand_model in enumerate(self._candidate_models()):
            try:
                resp = client.models.generate_content(
                    model=cand_model,
                    contents=contents,
                    config=config,
                )
                if idx > 0:
                    logger.info("Auto-healed Gemini model '%s' -> '%s'", self._model, cand_model)
                    self._model = cand_model
                return resp, cand_model
            except Exception as exc:
                msg = str(exc)
                if "404" in msg or "NOT_FOUND" in msg:
                    last_404 = exc
                    continue
                raise
        assert last_404 is not None
        raise last_404

    def _generate_sync_with_fallback(self, contents: Any, config: Any) -> Any:
        override = getattr(self, "_override_client", None)
        if override is not None:
            resp, _ = self._generate_sync_on_client(override, contents, config)
            return resp
        candidates = self._key_pool.iter_candidate_keys()
        if not candidates:
            rem = self._key_pool.soonest_recovery_seconds()
            raise RuntimeError(
                f"429 RESOURCE_EXHAUSTED: all {self._key_pool.total_keys} Google API key(s) in cooldown ({rem}s)"
            )
        last_exc: Exception | None = None
        for key in candidates:
            client = self._client_for_key(key)
            try:
                resp, _ = self._generate_sync_on_client(client, contents, config)
                self._key_pool.mark_success(key)
                self.last_error = None
                return resp
            except Exception as exc:
                if self._can_fallback_aq_to_ai_studio(key, exc):
                    try:
                        ai_client = self._client_for_key(key, force_ai_studio=True)
                        resp, _ = self._generate_sync_on_client(ai_client, contents, config)
                        self._key_pool.mark_success(key)
                        self.last_error = None
                        return resp
                    except Exception as retry_exc:
                        exc = retry_exc
                last_exc = exc
                self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        assert last_exc is not None
        raise last_exc

    async def call_native_fc(self, contents: Any, config: Any, *, timeout_seconds: float = 12.0) -> tuple[Any, str]:
        """Run native Gemini Function Calling with per-attempt timeout and automatic Google API key rotation."""
        override = getattr(self, "_override_client", None)
        if override is not None:
            return await asyncio.wait_for(
                asyncio.to_thread(self._generate_sync_on_client, override, contents, config),
                timeout=timeout_seconds,
            )
        candidates = self._key_pool.iter_candidate_keys()
        if not candidates:
            rem = self._key_pool.soonest_recovery_seconds()
            raise RuntimeError(
                f"429 RESOURCE_EXHAUSTED: all {self._key_pool.total_keys} Google API key(s) in cooldown ({rem}s)"
            )
        last_exc: Exception | None = None
        for key in candidates:
            client = self._client_for_key(key)
            try:
                resp, used_model = await asyncio.wait_for(
                    asyncio.to_thread(self._generate_sync_on_client, client, contents, config),
                    timeout=timeout_seconds,
                )
                self._key_pool.mark_success(key)
                self.last_error = None
                return resp, used_model
            except Exception as exc:
                if self._can_fallback_aq_to_ai_studio(key, exc):
                    try:
                        ai_client = self._client_for_key(key, force_ai_studio=True)
                        resp, used_model = await asyncio.wait_for(
                            asyncio.to_thread(self._generate_sync_on_client, ai_client, contents, config),
                            timeout=timeout_seconds,
                        )
                        self._key_pool.mark_success(key)
                        self.last_error = None
                        return resp, used_model
                    except Exception as retry_exc:
                        exc = retry_exc
                last_exc = exc
                self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    raise
        assert last_exc is not None
        raise last_exc

    def _minimal_thinking_cfg(self, types_mod: Any) -> Any:
        if not hasattr(types_mod, "ThinkingConfig"):
            return None
        try:
            if self._model.startswith("gemini-3") and hasattr(types_mod, "ThinkingLevel"):
                return types_mod.ThinkingConfig(thinking_level=types_mod.ThinkingLevel.MINIMAL)
            return types_mod.ThinkingConfig(thinking_budget=0)
        except Exception:
            return None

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
                thinking_config=self._minimal_thinking_cfg(types),
            )
            return self._generate_sync_with_fallback(prompt, config)

        try:
            response = await asyncio.wait_for(asyncio.to_thread(_call), timeout=15.0)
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
            self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
            if isinstance(exc, TimeoutError):
                active = self._key_pool.get_active_key()
                if active:
                    self._key_pool.mark_failed(active, exc)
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
            parts: list[Any] = [
                types.Part.from_bytes(
                    data=img,
                    mime_type=_vision_image_mime(img),
                )
                for img in images
            ]
            parts.append(prompt)
            config = types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=temperature,
                thinking_config=self._minimal_thinking_cfg(types),
            )
            return self._generate_sync_with_fallback(parts, config)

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
            self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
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
                thinking_config=self._minimal_thinking_cfg(types),
            )
            return self._generate_sync_with_fallback(prompt, config)

        try:
            response = await asyncio.wait_for(asyncio.to_thread(_call), timeout=15.0)
            usage_meta = getattr(response, "usage_metadata", None)
            usage = TokenUsage(
                input_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                output_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                model=self._model,
            )
            return (response.text or "").strip() or None, usage
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
            if isinstance(exc, TimeoutError):
                active = self._key_pool.get_active_key()
                if active:
                    self._key_pool.mark_failed(active, exc)
            logger.warning("Gemini text generation failed, falling back: %s", exc)
            return None, TokenUsage(model=self._model)

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        """True low-TTFT token streaming from Google AI Studio (`client.aio.models.generate_content_stream`)."""
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction or None,
            temperature=temperature,
            thinking_config=self._minimal_thinking_cfg(types),
        )
        override = getattr(self, "_override_client", None)
        if override is not None:
            try:
                stream = await override.aio.models.generate_content_stream(
                    model=self._model,
                    contents=prompt,
                    config=config,
                )
                async for chunk in stream:
                    piece = getattr(chunk, "text", None)
                    if piece:
                        yield piece
                return
            except Exception as exc:
                logger.debug("Gemini override async stream fell back to generate_text: %s", exc)
        else:
            candidates = self._key_pool.iter_candidate_keys()
            for key in candidates:
                try:
                    client = self._client_for_key(key)
                    stream = await client.aio.models.generate_content_stream(
                        model=self._model,
                        contents=prompt,
                        config=config,
                    )
                    emitted = False
                    async for chunk in stream:
                        piece = getattr(chunk, "text", None)
                        if piece:
                            emitted = True
                            yield piece
                    if emitted:
                        self._key_pool.mark_success(key)
                        return
                except Exception as exc:
                    rotated, _ = self._key_pool.mark_failed(key, exc)
                    logger.debug("Gemini async stream rotated/fell back (%s)", exc)
                    if not rotated:
                        break
        text, _ = await self.generate_text(prompt, system_instruction=system_instruction, temperature=temperature)
        if text:
            yield text

    async def embed_text(self, text: str) -> list[float] | None:
        norm_key = " ".join((text or "").lower().split())[:400]
        if not norm_key:
            return None
        cached = self._embed_cache.get(norm_key)
        if cached is not None:
            self._embed_cache.move_to_end(norm_key)
            return list(cached)

        from google.genai import types

        def _call_embed_with_rotation():
            if self._override_client is not None:
                return self._override_client.models.embed_content(
                    model=self._embedding_model,
                    contents=text,
                    config=types.EmbedContentConfig(output_dimensionality=self._embedding_dimensions),
                )
            candidates = self._key_pool.iter_candidate_keys()
            if not candidates:
                raise RuntimeError("All Google API keys in cooldown for embeddings.")
            last_exc: Exception | None = None
            for key in candidates:
                client = self._client_for_key(key)
                try:
                    resp = client.models.embed_content(
                        model=self._embedding_model,
                        contents=text,
                        config=types.EmbedContentConfig(output_dimensionality=self._embedding_dimensions),
                    )
                    self._key_pool.mark_success(key)
                    return resp
                except Exception as exc:
                    if self._can_fallback_aq_to_ai_studio(key, exc):
                        try:
                            ai_client = self._client_for_key(key, force_ai_studio=True)
                            resp = ai_client.models.embed_content(
                                model=self._embedding_model,
                                contents=text,
                                config=types.EmbedContentConfig(output_dimensionality=self._embedding_dimensions),
                            )
                            self._key_pool.mark_success(key)
                            return resp
                        except Exception as retry_exc:
                            exc = retry_exc
                    last_exc = exc
                    rotated, _ = self._key_pool.mark_failed(key, exc)
                    if not rotated:
                        raise
            assert last_exc is not None
            raise last_exc

        try:
            response = await asyncio.wait_for(asyncio.to_thread(_call_embed_with_rotation), timeout=4.0)
            embeddings = getattr(response, "embeddings", None)
            if embeddings and len(embeddings) > 0:
                vec = list(embeddings[0].values)
                self._embed_cache[norm_key] = vec
                if len(self._embed_cache) > self._embed_cache_max:
                    self._embed_cache.popitem(last=False)
                return list(vec)
            return None
        except Exception as exc:
            logger.warning("Gemini embedding failed: %s", exc)
            return None


_JSON_OBJECT_MODE_HOSTS = (
    "api.openai.com",
    "api.groq.com",
    "api.cerebras.ai",
    "api.mistral.ai",
    "api.sambanova.ai",
    "models.inference.ai.azure.com",
)


class OpenAIProvider(LLMProvider):
    """
    OpenAI-compatible REST provider via httpx with automatic API key pool rotation on 429/timeout/401/5xx.
    Powers OpenAI AND free-tier OpenAI-compatible AI APIs (Groq, Cerebras, OpenRouter, Mistral, SambaNova,
    GitHub Models, Hugging Face Inference Router).
    """

    name = "openai"

    def __init__(
        self,
        api_key: str = "",
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        embedding_model: str = "text-embedding-3-small",
        embedding_dimensions: int = 768,
        timeout_seconds: float = 12.0,
        *,
        key_pool: ApiKeyPool | None = None,
        provider_name: str = "openai",
        extra_headers: dict[str, str] | None = None,
        supports_embeddings: bool = True,
    ):
        self.name = provider_name
        self._key_pool = key_pool if key_pool is not None else ApiKeyPool(provider_name, [api_key] if api_key else [])
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._embedding_model = embedding_model
        self._embedding_dimensions = embedding_dimensions
        self._timeout = timeout_seconds
        self._extra_headers = dict(extra_headers or {})
        self._supports_embeddings = supports_embeddings
        self.last_error: str | None = None

    @property
    def key_pool(self) -> ApiKeyPool:
        return self._key_pool

    @property
    def embedding_backend(self) -> str | None:
        return self.name if (self._supports_embeddings and self.name == "openai") else None

    def _headers(self, key: str) -> dict[str, str]:
        hdrs = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        hdrs.update(self._extra_headers)
        return hdrs

    def _supports_json_object_format(self) -> bool:
        return any(host in self._base_url for host in _JSON_OBJECT_MODE_HOSTS)

    async def _chat_once(
        self,
        *,
        key: str,
        messages: list[dict[str, Any]],
        temperature: float,
        json_mode: bool,
        stream: bool,
    ) -> tuple[str | None, TokenUsage]:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "stream": stream,
        }
        if json_mode and self._supports_json_object_format():
            body["response_format"] = {"type": "json_object"}

        chunks: list[str] = []
        in_tok = 0
        out_tok = 0
        http_timeout = httpx.Timeout(self._timeout, connect=min(5.0, self._timeout))
        async with httpx.AsyncClient(timeout=http_timeout) as client:
            if not stream:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(key),
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                content = (((choices[0] if choices else {}).get("message") or {}).get("content") or "").strip()
                u = data.get("usage") or {}
                return content or None, TokenUsage(
                    input_tokens=int(u.get("prompt_tokens") or 0),
                    output_tokens=int(u.get("completion_tokens") or 0),
                    model=self._model,
                )

            async with client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers=self._headers(key),
                json=body,
            ) as resp:
                resp.raise_for_status()
                ctype = (resp.headers.get("content-type") or "").lower()
                if "text/event-stream" in ctype or "stream" in ctype:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if not payload or payload == "[DONE]":
                            break
                        try:
                            obj = json.loads(payload)
                        except Exception:
                            continue
                        u = obj.get("usage")
                        if isinstance(u, dict):
                            in_tok = int(u.get("prompt_tokens") or in_tok)
                            out_tok = int(u.get("completion_tokens") or out_tok)
                        choices = obj.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta") or choices[0].get("message") or {}
                            piece = delta.get("content")
                            if piece:
                                chunks.append(str(piece))
                else:
                    raw = await resp.aread()
                    data = json.loads(raw.decode("utf-8"))
                    choices = data.get("choices") or []
                    content = (((choices[0] if choices else {}).get("message") or {}).get("content") or "").strip()
                    if content:
                        chunks.append(content)
                    u = data.get("usage") or {}
                    in_tok = int(u.get("prompt_tokens") or 0)
                    out_tok = int(u.get("completion_tokens") or 0)
        text = "".join(chunks).strip()
        return text or None, TokenUsage(input_tokens=in_tok, output_tokens=out_tok, model=self._model)

    async def _chat(
        self,
        *,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> tuple[str | None, TokenUsage]:
        candidates = self._key_pool.iter_candidate_keys()
        if not candidates:
            rem = self._key_pool.soonest_recovery_seconds()
            self.last_error = f"{self.name}: all API keys in cooldown ({rem}s)"
            return None, TokenUsage(model=self._model)

        for key in candidates:
            try:
                text, usage = await asyncio.wait_for(
                    self._chat_once(
                        key=key,
                        messages=messages,
                        temperature=temperature,
                        json_mode=json_mode,
                        stream=True,
                    ),
                    timeout=self._timeout,
                )
                if text:
                    self._key_pool.mark_success(key)
                    self.last_error = None
                    return text, usage
                # Retry non-stream once if streamed response yielded empty text
                text, usage = await asyncio.wait_for(
                    self._chat_once(
                        key=key,
                        messages=messages,
                        temperature=temperature,
                        json_mode=json_mode,
                        stream=False,
                    ),
                    timeout=self._timeout,
                )
                if text:
                    self._key_pool.mark_success(key)
                    self.last_error = None
                    return text, usage
            except Exception as exc:
                self.last_error = f"{self.name}({type(exc).__name__}): {str(exc)[:180]}"
                logger.warning(
                    "%s chat failed for model=%s (%s: %s); rotating/falling back.",
                    self.name,
                    self._model,
                    type(exc).__name__,
                    exc,
                )
                rotated, _ = self._key_pool.mark_failed(key, exc)
                if not rotated:
                    # If JSON mode response_format was rejected (HTTP 400), retry once without json_mode
                    if json_mode and "400" in str(exc):
                        try:
                            text, usage = await asyncio.wait_for(
                                self._chat_once(
                                    key=key,
                                    messages=messages,
                                    temperature=temperature,
                                    json_mode=False,
                                    stream=False,
                                ),
                                timeout=self._timeout,
                            )
                            if text:
                                self._key_pool.mark_success(key)
                                self.last_error = None
                                return text, usage
                        except Exception as inner_exc:
                            self.last_error = f"{self.name}({type(inner_exc).__name__}): {str(inner_exc)[:180]}"
                    return None, TokenUsage(model=self._model)
        return None, TokenUsage(model=self._model)

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        schema_str = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        sys_text = (
            f"{system_instruction}\n\nRespond ONLY with a valid JSON object matching this schema:\n{schema_str}"
        ).strip()
        messages = [
            {"role": "system", "content": sys_text},
            {"role": "user", "content": prompt},
        ]
        text, usage = await self._chat(messages=messages, temperature=temperature, json_mode=True)
        if not text:
            return None, usage
        try:
            return response_model.model_validate_json(_extract_json_block(text)), usage
        except Exception as exc:
            self.last_error = f"{self.name} JSON validation: {str(exc)[:180]}"
            logger.warning("%s structured JSON validation failed: %s", self.name, exc)
            return None, usage

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        schema_str = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        sys_text = (
            f"{system_instruction}\n\nRespond ONLY with a valid JSON object matching this schema:\n{schema_str}"
        ).strip()
        user_content: list[dict[str, Any]] = [
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{_vision_image_mime(img)};base64,{base64.b64encode(img).decode('ascii')}"
                },
            }
            for img in images
        ]
        user_content.append({"type": "text", "text": prompt})
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": sys_text},
            {"role": "user", "content": user_content},
        ]
        text, usage = await self._chat(messages=messages, temperature=temperature, json_mode=True)
        if not text:
            return None, usage
        try:
            return response_model.model_validate_json(_extract_json_block(text)), usage
        except Exception as exc:
            self.last_error = f"{self.name} vision JSON validation: {str(exc)[:180]}"
            logger.warning("%s vision structured JSON validation failed: %s", self.name, exc)
            return None, usage

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        messages: list[dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})
        return await self._chat(messages=messages, temperature=temperature, json_mode=False)

    async def embed_text(self, text: str) -> list[float] | None:
        if not self._supports_embeddings:
            return None
        embed_timeout = min(self._timeout, 3.0)
        candidates = self._key_pool.iter_candidate_keys()
        for key in candidates:
            try:
                async with httpx.AsyncClient(timeout=embed_timeout) as client:
                    resp = await client.post(
                        f"{self._base_url}/embeddings",
                        headers=self._headers(key),
                        json={
                            "model": self._embedding_model,
                            "input": text,
                            "dimensions": self._embedding_dimensions,
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                items = data.get("data") or []
                if items and isinstance(items[0].get("embedding"), list):
                    self._key_pool.mark_success(key)
                    return [float(x) for x in items[0]["embedding"]]
                return None
            except Exception as exc:
                rotated, _ = self._key_pool.mark_failed(key, exc)
                logger.warning("%s embedding failed: %s", self.name, exc)
                if not rotated:
                    return None
        return None


class HybridLLMRouter(LLMProvider):
    """
    Hybrid Local + Cloud LLM Router:
    - Tries local Ollama first for fast, zero-cost calls (visual browser steps, intent, harness loops).
    - Seamlessly falls back to Cloud LLM (OpenAI or Gemini) when Ollama is unavailable/returns None.
    - Uses Cloud LLM for embeddings when Supabase pgvector expects 768d vectors, else local Ollama embeddings.
    """

    name = "hybrid"

    def __init__(self, local: OllamaProvider, cloud: LLMProvider | None = None):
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

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        emitted = False
        async for chunk in self.local.generate_text_stream(
            prompt, system_instruction=system_instruction, temperature=temperature
        ):
            emitted = True
            yield chunk
        if not emitted and self.cloud is not None:
            async for chunk in self.cloud.generate_text_stream(
                prompt, system_instruction=system_instruction, temperature=temperature
            ):
                yield chunk

    async def embed_text(self, text: str) -> list[float] | None:
        if self.cloud is not None:
            vec = await self.cloud.embed_text(text)
            if vec is not None:
                return vec
        return await self.local.embed_text(text)

    @property
    def embedding_backend(self) -> str | None:
        cloud = self.cloud.embedding_backend if self.cloud is not None else None
        return cloud or self.local.embedding_backend


class EmbeddingOverrideProvider(LLMProvider):
    """
    Routes chat / structured / vision calls to `chat` and `embed_text` to a separate `embedder`.
    Used when the chat provider cannot embed (e.g. an OpenAI-compatible proxy without /embeddings).
    `embedder=None` disables embeddings entirely (no network calls; search falls back to keywords).
    """

    def __init__(self, chat: LLMProvider, embedder: LLMProvider | None):
        self.chat = chat
        self.embedder = embedder
        # Keep the chat provider's name so health/cost/bootstrap checks keyed on it behave unchanged.
        self.name = chat.name

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        return await self.chat.generate_structured(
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
        return await self.chat.generate_vision_structured(
            prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
        )

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return await self.chat.generate_text(prompt, system_instruction=system_instruction, temperature=temperature)

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        async for chunk in self.chat.generate_text_stream(
            prompt, system_instruction=system_instruction, temperature=temperature
        ):
            yield chunk

    async def embed_text(self, text: str) -> list[float] | None:
        if self.embedder is None:
            return None
        return await self.embedder.embed_text(text)

    @property
    def embedding_backend(self) -> str | None:
        return self.embedder.embedding_backend if self.embedder is not None else None

    def __getattr__(self, item: str) -> Any:
        # Provider-specific helpers (e.g. OllamaProvider.list_installed_models) stay reachable.
        if item in {"chat", "embedder"}:
            raise AttributeError(item)
        return getattr(self.chat, item)


def _pool_from_map(
    key_pools: dict[str, ApiKeyPool] | None,
    name: str,
    keys: list[str],
    settings: Settings,
) -> ApiKeyPool:
    if key_pools is not None and name in key_pools:
        return key_pools[name]
    pool = ApiKeyPool(
        name,
        keys,
        rate_limit_cooldown_seconds=settings.api_budget_429_cooldown_seconds,
        timeout_cooldown_seconds=settings.api_key_timeout_cooldown_seconds,
        auth_cooldown_seconds=settings.api_key_auth_cooldown_seconds,
    )
    if key_pools is not None and keys:
        key_pools[name] = pool
    return pool


def _try_build_openai(
    settings: Settings,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> OpenAIProvider | None:
    if not settings.uses_openai:
        return None
    pool = _pool_from_map(key_pools, "openai", settings.all_openai_api_keys, settings)
    return OpenAIProvider(
        api_key=settings.all_openai_api_keys[0],
        model=settings.openai_model,
        base_url=settings.openai_base_url,
        embedding_model=settings.openai_embedding_model,
        embedding_dimensions=settings.openai_embedding_dimensions,
        timeout_seconds=settings.openai_timeout_seconds,
        key_pool=pool,
        provider_name="openai",
        supports_embeddings=True,
    )


def _try_build_gemini(
    settings: Settings,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> GeminiProvider | None:
    if not settings.uses_gemini:
        return None
    keys = settings.all_gemini_api_keys
    pool = _pool_from_map(key_pools, "gemini", keys, settings)
    try:
        return GeminiProvider(
            api_key=keys[0],
            model=settings.gemini_model,
            embedding_model=settings.gemini_embedding_model,
            embedding_dimensions=settings.gemini_embedding_dimensions,
            key_pool=pool,
            fallback_models=settings.gemini_fallback_model_list,
        )
    except Exception as exc:
        logger.warning("Could not initialize GeminiProvider (%s).", exc)
        return None


def _try_build_free_cloud_providers(
    settings: Settings,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> list[OpenAIProvider]:
    """Build all configured free-tier OpenAI-compatible AI API providers for automatic rotation."""
    if settings.normalized_llm_mode == "full_local":
        return []
    specs: list[tuple[str, list[str], str, str, dict[str, str] | None]] = [
        ("groq", settings.all_groq_api_keys, settings.groq_base_url, settings.groq_model, None),
        ("cerebras", settings.all_cerebras_api_keys, settings.cerebras_base_url, settings.cerebras_model, None),
        (
            "openrouter",
            settings.all_openrouter_api_keys,
            settings.openrouter_base_url,
            settings.openrouter_model,
            {"HTTP-Referer": "https://momo-ai-agent.vercel.app", "X-Title": "MoMo AI Fashion Agent"},
        ),
        ("mistral", settings.all_mistral_api_keys, settings.mistral_base_url, settings.mistral_model, None),
        ("sambanova", settings.all_sambanova_api_keys, settings.sambanova_base_url, settings.sambanova_model, None),
        (
            "github_models",
            settings.all_github_models_api_keys,
            settings.github_models_base_url,
            settings.github_models_model,
            None,
        ),
        ("huggingface", settings.all_hf_api_keys, settings.hf_base_url, settings.hf_model, None),
    ]
    built: list[OpenAIProvider] = []
    for pname, keys, base_url, model, extra_headers in specs:
        if not keys:
            continue
        pool = _pool_from_map(key_pools, pname, keys, settings)
        built.append(
            OpenAIProvider(
                api_key=keys[0],
                model=model,
                base_url=base_url,
                timeout_seconds=settings.openai_timeout_seconds,
                key_pool=pool,
                provider_name=pname,
                extra_headers=extra_headers,
                supports_embeddings=False,
            )
        )
    return built


class MultiProviderLLMRouter(LLMProvider):
    """
    Rotating multi-provider cloud LLM router across Google Gemini/Vertex, OpenAI, and free-tier AI APIs
    (Groq, Cerebras, OpenRouter, Mistral, SambaNova, GitHub Models, Hugging Face).

    When any provider times out, hits usage/rate limits, or returns None, places that provider in short
    cooldown and immediately rotates to the next healthy provider within the same request.
    """

    def __init__(
        self,
        providers: list[LLMProvider],
        *,
        cooldown_seconds: float = 90.0,
        auto_rotate: bool = False,
    ):
        if not providers:
            raise ValueError("MultiProviderLLMRouter requires at least 1 provider.")
        self.providers: list[LLMProvider] = list(providers)
        self.primary: LLMProvider = self.providers[0]
        self.fallback: LLMProvider = self.providers[1] if len(self.providers) > 1 else self.providers[0]
        self.name = "+".join(p.name for p in self.providers)
        self._cooldown = max(10.0, float(cooldown_seconds))
        self._auto_rotate = bool(auto_rotate)
        self._down_until: dict[str, float] = {}
        self._cursor = 0
        self.last_error: str | None = None

    def _is_healthy(self, prov: LLMProvider) -> bool:
        pool = getattr(prov, "key_pool", None)
        if isinstance(pool, ApiKeyPool) and pool.total_keys > 0 and not pool.has_available_key():
            return False
        return time.monotonic() >= self._down_until.get(prov.name, 0.0)

    def _mark_down(self, prov: LLMProvider) -> None:
        self._down_until[prov.name] = time.monotonic() + self._cooldown
        idx = self.providers.index(prov)
        if len(self.providers) > 1:
            self._cursor = (idx + 1) % len(self.providers)
        logger.warning(
            "Cloud LLM provider '%s' unavailable/exhausted; rotating to next provider for %.0fs.",
            prov.name,
            self._cooldown,
        )

    def _mark_ok(self, prov: LLMProvider) -> None:
        self._down_until.pop(prov.name, None)

    def _ordered_candidates(self) -> list[LLMProvider]:
        n = len(self.providers)
        rotated_indices = [(self._cursor + i) % n for i in range(n)]
        healthy_indices = [i for i in rotated_indices if self._is_healthy(self.providers[i])]
        if healthy_indices:
            if self._auto_rotate and n > 1:
                self._cursor = (healthy_indices[0] + 1) % n
            return [self.providers[i] for i in healthy_indices]
        # If every provider is in cooldown, try the one recovering soonest as last resort
        return [min(self.providers, key=lambda p: self._down_until.get(p.name, 0.0))]

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        last_usage = TokenUsage(model=self.name)
        errors: list[str] = []
        for prov in self._ordered_candidates():
            res, usage = await prov.generate_structured(
                prompt, response_model, system_instruction=system_instruction, temperature=temperature
            )
            last_usage = usage
            if res is not None:
                self._mark_ok(prov)
                self.last_error = None
                return res, usage
            err = getattr(prov, "last_error", None)
            if err:
                errors.append(f"{prov.name}: {err}")
            self._mark_down(prov)
        self.last_error = " | ".join(errors) if errors else "all cloud providers returned None"
        return None, last_usage

    async def generate_vision_structured(
        self,
        prompt: str,
        images: list[bytes],
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        last_usage = TokenUsage(model=self.name)
        for prov in self._ordered_candidates():
            res, usage = await prov.generate_vision_structured(
                prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
            )
            last_usage = usage
            if res is not None:
                self._mark_ok(prov)
                return res, usage
            self._mark_down(prov)
        return None, last_usage

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        last_usage = TokenUsage(model=self.name)
        for prov in self._ordered_candidates():
            res, usage = await prov.generate_text(
                prompt, system_instruction=system_instruction, temperature=temperature
            )
            last_usage = usage
            if res is not None:
                self._mark_ok(prov)
                return res, usage
            self._mark_down(prov)
        return None, last_usage

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        for prov in self._ordered_candidates():
            emitted = False
            async for chunk in prov.generate_text_stream(
                prompt, system_instruction=system_instruction, temperature=temperature
            ):
                emitted = True
                yield chunk
            if emitted:
                self._mark_ok(prov)
                return
            self._mark_down(prov)

    async def embed_text(self, text: str) -> list[float] | None:
        for prov in self.providers:
            if prov.embedding_backend is None:
                continue
            if not self._is_healthy(prov):
                continue
            vec = await prov.embed_text(text)
            if vec is not None:
                return vec
        for prov in self.providers:
            if prov.embedding_backend is not None:
                vec = await prov.embed_text(text)
                if vec is not None:
                    return vec
        return None

    @property
    def embedding_backend(self) -> str | None:
        for prov in self.providers:
            if prov.embedding_backend:
                return prov.embedding_backend
        return None


class FallbackCloudLLMRouter(MultiProviderLLMRouter):
    """Backward-compatible 2-provider router (`primary` + `fallback`) built on MultiProviderLLMRouter."""

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider,
        cooldown_seconds: float = 300.0,
        *,
        auto_rotate: bool = False,
    ):
        super().__init__([primary, fallback], cooldown_seconds=cooldown_seconds, auto_rotate=auto_rotate)
        self.primary = primary
        self.fallback = fallback


def _try_build_cloud_llm(
    settings: Settings,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> LLMProvider | None:
    providers: list[LLMProvider] = []
    openai = _try_build_openai(settings, key_pools)
    gemini = _try_build_gemini(settings, key_pools)
    google_first = bool(settings.prefer_google_first or settings.all_vertex_api_keys)
    if google_first:
        if gemini is not None:
            providers.append(gemini)
        if openai is not None:
            providers.append(openai)
    else:
        if openai is not None:
            providers.append(openai)
        if gemini is not None:
            providers.append(gemini)
    providers.extend(_try_build_free_cloud_providers(settings, key_pools))
    if not providers:
        return None
    if len(providers) == 1:
        return providers[0]
    if len(providers) == 2 and openai is not None and gemini is not None and not google_first:
        return FallbackCloudLLMRouter(
            primary=openai,
            fallback=gemini,
            cooldown_seconds=settings.api_budget_429_cooldown_seconds,
            auto_rotate=settings.llm_auto_rotate_providers,
        )
    return MultiProviderLLMRouter(
        providers,
        cooldown_seconds=settings.api_budget_429_cooldown_seconds,
        auto_rotate=settings.llm_auto_rotate_providers,
    )


def _build_ollama(settings: Settings) -> OllamaProvider:
    return OllamaProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        vision_model=settings.effective_ollama_vision_model,
        embedding_model=settings.ollama_embedding_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )


def _build_chat_provider(
    settings: Settings,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> LLMProvider:
    mode = settings.normalized_llm_mode
    if mode == "full_local":
        return _build_ollama(settings)

    cloud = _try_build_cloud_llm(settings, key_pools)
    if mode == "hybrid":
        return HybridLLMRouter(local=_build_ollama(settings), cloud=cloud)

    # full_cloud (default — preserves exact existing behavior & test determinism)
    return cloud if cloud is not None else LocalHeuristicProvider()


def _build_embedder(
    settings: Settings,
    choice: str,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> LLMProvider | None:
    if choice == "none":
        return None
    if choice == "ollama":
        return _build_ollama(settings)
    # Cloud embedders still honour LLM_MODE=full_local and DISABLE_GEMINI_API.
    embedder = _try_build_gemini(settings, key_pools) if choice == "gemini" else _try_build_openai(settings, key_pools)
    if embedder is None:
        logger.warning(
            "EMBEDDING_PROVIDER=%s is not usable (missing API key, disabled, or full_local mode); "
            "semantic search falls back to keyword search.",
            choice,
        )
    return embedder


def build_llm_provider(
    settings: Settings,
    *,
    key_pools: dict[str, ApiKeyPool] | None = None,
) -> LLMProvider:
    """
    3-mode factory respecting DISABLE_GEMINI_API, Google AI Studio/Vertex Express pools,
    OpenAI pools, and free-tier OpenAI-compatible AI API pools (Groq, Cerebras, OpenRouter,
    Mistral, SambaNova, GitHub Models, Hugging Face).
    """
    chat = _build_chat_provider(settings, key_pools)
    choice = settings.normalized_embedding_provider
    if choice == "auto":
        return chat
    return EmbeddingOverrideProvider(chat=chat, embedder=_build_embedder(settings, choice, key_pools))


# Export json helper for tests/debugging
__all__ = [
    "EmbeddingOverrideProvider",
    "FallbackCloudLLMRouter",
    "GeminiProvider",
    "HybridLLMRouter",
    "LLMProvider",
    "LocalHeuristicProvider",
    "MultiProviderLLMRouter",
    "OllamaProvider",
    "OpenAIProvider",
    "TokenUsage",
    "build_llm_provider",
    "json",
]
