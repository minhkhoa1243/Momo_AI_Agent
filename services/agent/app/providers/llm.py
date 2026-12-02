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
        self._embed_cache: OrderedDict[str, list[float]] = OrderedDict()
        self._embed_cache_max = 256

    def _generate_sync_with_fallback(self, contents: Any, config: Any) -> Any:
        try:
            return self._client.models.generate_content(
                model=self._model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            msg = str(exc)
            if ("404" in msg or "NOT_FOUND" in msg) and self._model != "gemini-2.5-flash":
                resp = self._client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=contents,
                    config=config,
                )
                logger.info("Auto-healed Gemini model '%s' -> 'gemini-2.5-flash'", self._model)
                self._model = "gemini-2.5-flash"
                return resp
            raise

    @staticmethod
    def _zero_thinking_cfg(types_mod: Any) -> Any:
        if hasattr(types_mod, "ThinkingConfig"):
            try:
                return types_mod.ThinkingConfig(thinking_budget=0)
            except Exception:
                return None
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
                thinking_config=self._zero_thinking_cfg(types),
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
            parts: list[Any] = [
                types.Part.from_bytes(
                    data=img,
                    mime_type="image/jpeg" if img[:3] == b"\xff\xd8\xff" else "image/png",
                )
                for img in images
            ]
            parts.append(prompt)
            config = types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                response_mime_type="application/json",
                response_schema=response_model,
                temperature=temperature,
                thinking_config=self._zero_thinking_cfg(types),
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
                thinking_config=self._zero_thinking_cfg(types),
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

        thinking_cfg = None
        if hasattr(types, "ThinkingConfig"):
            try:
                thinking_cfg = types.ThinkingConfig(thinking_budget=0)
            except Exception:
                thinking_cfg = None

        config = types.GenerateContentConfig(
            system_instruction=system_instruction or None,
            temperature=temperature,
            thinking_config=thinking_cfg,
        )
        try:
            stream = await self._client.aio.models.generate_content_stream(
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
            logger.debug("Gemini async stream fell back to generate_text: %s", exc)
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

        def _call():
            return self._client.models.embed_content(
                model=self._embedding_model,
                contents=text,
                config=types.EmbedContentConfig(output_dimensionality=self._embedding_dimensions),
            )

        try:
            response = await asyncio.wait_for(asyncio.to_thread(_call), timeout=3.5)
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


class OpenAIProvider(LLMProvider):
    """OpenAI / ChatGPT REST provider via httpx supporting structured JSON, vision, and embeddings."""

    name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        embedding_model: str = "text-embedding-3-small",
        embedding_dimensions: int = 768,
        timeout_seconds: float = 12.0,
    ):
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._embedding_model = embedding_model
        self._embedding_dimensions = embedding_dimensions
        self._timeout = timeout_seconds

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def _chat(
        self,
        *,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> tuple[str | None, TokenUsage]:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        # Only pass response_format on official OpenAI endpoint; third-party proxies often reject it.
        if json_mode and "api.openai.com" in self._base_url:
            body["response_format"] = {"type": "json_object"}

        async def _do_request() -> tuple[str | None, TokenUsage]:
            chunks: list[str] = []
            in_tok = 0
            out_tok = 0
            http_timeout = httpx.Timeout(self._timeout, connect=min(5.0, self._timeout))
            async with httpx.AsyncClient(timeout=http_timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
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

        try:
            return await asyncio.wait_for(_do_request(), timeout=self._timeout)
        except Exception as exc:
            logger.warning(
                "OpenAI chat failed for model=%s (%s: %s); falling back.",
                self._model,
                type(exc).__name__,
                exc,
            )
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
            logger.warning("OpenAI structured JSON validation failed: %s", exc)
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
                "image_url": {"url": f"data:image/png;base64,{base64.b64encode(img).decode('ascii')}"},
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
            logger.warning("OpenAI vision structured JSON validation failed: %s", exc)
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
        embed_timeout = min(self._timeout, 3.0)
        try:
            async with httpx.AsyncClient(timeout=embed_timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/embeddings",
                    headers=self._headers(),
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
                return [float(x) for x in items[0]["embedding"]]
            return None
        except Exception as exc:
            logger.warning("OpenAI embedding failed: %s", exc)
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


def _try_build_openai(settings: Settings) -> OpenAIProvider | None:
    if not settings.uses_openai:
        return None
    return OpenAIProvider(
        api_key=settings.openai_api_key,
        model=settings.openai_model,
        base_url=settings.openai_base_url,
        embedding_model=settings.openai_embedding_model,
        embedding_dimensions=settings.openai_embedding_dimensions,
        timeout_seconds=settings.openai_timeout_seconds,
    )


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


class FallbackCloudLLMRouter(LLMProvider):
    """
    Resilient cloud LLM router (e.g. OpenAI primary -> Gemini fallback) with a short circuit breaker.
    Prevents AGENT_TIMEOUT when an OpenAI-compatible proxy hangs, rate-limits, or rejects /embeddings.
    """

    def __init__(
        self,
        primary: LLMProvider,
        fallback: LLMProvider,
        cooldown_seconds: float = 300.0,
    ):
        self.primary = primary
        self.fallback = fallback
        self.name = f"{primary.name}+{fallback.name}"
        self._cooldown = cooldown_seconds
        self._primary_down_until = 0.0

    def _primary_healthy(self) -> bool:
        return time.monotonic() >= self._primary_down_until

    def _trip_primary(self) -> None:
        self._primary_down_until = time.monotonic() + self._cooldown
        logger.warning(
            "Primary cloud LLM '%s' failed; routing directly to '%s' for %.0fs.",
            self.primary.name,
            self.fallback.name,
            self._cooldown,
        )

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        if self._primary_healthy():
            res, usage = await self.primary.generate_structured(
                prompt, response_model, system_instruction=system_instruction, temperature=temperature
            )
            if res is not None:
                return res, usage
            self._trip_primary()
        return await self.fallback.generate_structured(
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
        if self._primary_healthy():
            res, usage = await self.primary.generate_vision_structured(
                prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
            )
            if res is not None:
                return res, usage
            self._trip_primary()
        return await self.fallback.generate_vision_structured(
            prompt, images, response_model, system_instruction=system_instruction, temperature=temperature
        )

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        if self._primary_healthy():
            res, usage = await self.primary.generate_text(
                prompt, system_instruction=system_instruction, temperature=temperature
            )
            if res is not None:
                return res, usage
            self._trip_primary()
        return await self.fallback.generate_text(prompt, system_instruction=system_instruction, temperature=temperature)

    async def generate_text_stream(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        if self._primary_healthy():
            emitted = False
            async for chunk in self.primary.generate_text_stream(
                prompt, system_instruction=system_instruction, temperature=temperature
            ):
                emitted = True
                yield chunk
            if emitted:
                return
            self._trip_primary()
        async for chunk in self.fallback.generate_text_stream(
            prompt, system_instruction=system_instruction, temperature=temperature
        ):
            yield chunk

    async def embed_text(self, text: str) -> list[float] | None:
        if self._primary_healthy():
            vec = await self.primary.embed_text(text)
            if vec is not None:
                return vec
        return await self.fallback.embed_text(text)

    @property
    def embedding_backend(self) -> str | None:
        return self.primary.embedding_backend or self.fallback.embedding_backend


def _try_build_cloud_llm(settings: Settings) -> LLMProvider | None:
    openai = _try_build_openai(settings)
    gemini = _try_build_gemini(settings)
    if openai is not None and gemini is not None:
        return FallbackCloudLLMRouter(primary=openai, fallback=gemini)
    return openai or gemini


def _build_ollama(settings: Settings) -> OllamaProvider:
    return OllamaProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        vision_model=settings.effective_ollama_vision_model,
        embedding_model=settings.ollama_embedding_model,
        timeout_seconds=settings.ollama_timeout_seconds,
    )


def _build_chat_provider(settings: Settings) -> LLMProvider:
    mode = settings.normalized_llm_mode
    if mode == "full_local":
        return _build_ollama(settings)

    cloud = _try_build_cloud_llm(settings)
    if mode == "hybrid":
        return HybridLLMRouter(local=_build_ollama(settings), cloud=cloud)

    # full_cloud (default — preserves exact existing behavior & test determinism)
    return cloud if cloud is not None else LocalHeuristicProvider()


def _build_embedder(settings: Settings, choice: str) -> LLMProvider | None:
    if choice == "none":
        return None
    if choice == "ollama":
        return _build_ollama(settings)
    # Cloud embedders still honour LLM_MODE=full_local and DISABLE_GEMINI_API.
    embedder = _try_build_gemini(settings) if choice == "gemini" else _try_build_openai(settings)
    if embedder is None:
        logger.warning(
            "EMBEDDING_PROVIDER=%s is not usable (missing API key, disabled, or full_local mode); "
            "semantic search falls back to keyword search.",
            choice,
        )
    return embedder


def build_llm_provider(settings: Settings) -> LLMProvider:
    """
    3-mode factory respecting DISABLE_GEMINI_API and OPENAI_API_KEY:
    - full_local: OllamaProvider only (cloud LLMs disabled)
    - hybrid: HybridLLMRouter(local=Ollama, cloud=OpenAI/Gemini if enabled)
    - full_cloud: OpenAIProvider or GeminiProvider if enabled, else LocalHeuristicProvider

    EMBEDDING_PROVIDER (default `auto`) can route `embed_text` to a different backend than chat,
    e.g. chat via an OpenAI-compatible proxy while embeddings come from Gemini or Ollama.
    """
    chat = _build_chat_provider(settings)
    choice = settings.normalized_embedding_provider
    if choice == "auto":
        return chat
    return EmbeddingOverrideProvider(chat=chat, embedder=_build_embedder(settings, choice))


# Export json helper for tests/debugging
__all__ = [
    "EmbeddingOverrideProvider",
    "FallbackCloudLLMRouter",
    "GeminiProvider",
    "HybridLLMRouter",
    "LLMProvider",
    "LocalHeuristicProvider",
    "OllamaProvider",
    "OpenAIProvider",
    "TokenUsage",
    "build_llm_provider",
    "json",
]
