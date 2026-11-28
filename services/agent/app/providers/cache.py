from __future__ import annotations

import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from app.config import Settings

logger = logging.getLogger(__name__)


class CacheProvider(ABC):
    name: str = "abstract"

    @abstractmethod
    async def get_json(self, key: str) -> Any | None:
        """Fetch cached JSON payload or None on miss/error."""

    @abstractmethod
    async def set_json(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        """Store JSON payload with TTL."""


class InMemoryTTLCache(CacheProvider):
    """Local TTL cache for zero-config development & tests."""

    name = "memory"

    def __init__(self, max_entries: int = 512):
        self._store: dict[str, tuple[float, str]] = {}
        self._max_entries = max_entries

    async def get_json(self, key: str) -> Any | None:
        item = self._store.get(key)
        if not item:
            return None
        expires_at, raw = item
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        if len(self._store) >= self._max_entries:
            # Evict oldest entry
            oldest_key = min(self._store, key=lambda k: self._store[k][0])
            self._store.pop(oldest_key, None)
        self._store[key] = (time.monotonic() + ttl_seconds, json.dumps(value, default=str))


class UpstashRedisCache(CacheProvider):
    """Serverless Upstash Redis REST cache (Overview §7.1, B7)."""

    name = "upstash_redis"

    def __init__(self, rest_url: str, rest_token: str):
        from upstash_redis import Redis

        self._client = Redis(url=rest_url, token=rest_token)

    async def get_json(self, key: str) -> Any | None:
        try:
            raw = await asyncio.to_thread(self._client.get, key)
            if raw is None:
                return None
            return json.loads(raw) if isinstance(raw, str) else raw
        except Exception as exc:
            logger.warning("Upstash Redis get failed for %s: %s", key, exc)
            return None

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        try:
            payload = json.dumps(value, default=str)
            await asyncio.to_thread(self._client.setex, key, ttl_seconds, payload)
        except Exception as exc:
            logger.warning("Upstash Redis set failed for %s: %s", key, exc)


def build_cache_provider(settings: Settings) -> CacheProvider:
    if settings.uses_upstash:
        try:
            return UpstashRedisCache(
                rest_url=settings.upstash_redis_rest_url,
                rest_token=settings.upstash_redis_rest_token,
            )
        except Exception as exc:
            logger.warning("Could not initialize UpstashRedisCache (%s); using in-memory cache.", exc)
    return InMemoryTTLCache()
