"""Kho key-value cho render job, combo và cache render.

- memory: dict trong tiến trình. CHỈ đúng khi chạy 1 worker (dev, test).
- upstash: Upstash Redis REST — bắt buộc trên Railway khi uvicorn --workers > 1,
  vì request "poll" có thể rơi vào worker khác worker đã tạo job.
"""

from __future__ import annotations

import time

from ..config import OutfitSettings


class MemoryJobStore:
    name = "memory"

    def __init__(self) -> None:
        self._d: dict[str, tuple[str, float]] = {}

    async def get(self, key: str) -> str | None:
        v = self._d.get(key)
        if not v:
            return None
        if v[1] < time.time():
            self._d.pop(key, None)
            return None
        return v[0]

    async def set(self, key: str, value: str, ttl_s: int = 3600) -> None:
        self._d[key] = (value, time.time() + ttl_s)

    async def claim(self, key: str, ttl_s: int) -> bool:
        if await self.get(key) is not None:
            return False
        await self.set(key, "1", ttl_s)
        return True

    async def release(self, key: str) -> None:
        self._d.pop(key, None)


class UpstashJobStore:
    name = "upstash"

    def __init__(self, s: OutfitSettings):
        from upstash_redis.asyncio import Redis  # extra "cloud"

        if not (s.upstash_redis_rest_url and s.upstash_redis_rest_token):
            raise RuntimeError("JOB_STORE=upstash cần UPSTASH_REDIS_REST_URL và UPSTASH_REDIS_REST_TOKEN")
        self.r = Redis(url=s.upstash_redis_rest_url, token=s.upstash_redis_rest_token)

    async def get(self, key: str) -> str | None:
        return await self.r.get(f"outfit:{key}")

    async def set(self, key: str, value: str, ttl_s: int = 3600) -> None:
        await self.r.set(f"outfit:{key}", value, ex=ttl_s)

    async def claim(self, key: str, ttl_s: int) -> bool:
        return bool(await self.r.set(f"outfit:{key}", "1", ex=ttl_s, nx=True))

    async def release(self, key: str) -> None:
        await self.r.delete(f"outfit:{key}")


def build_job_store(s: OutfitSettings):
    if s.job_store == "upstash":
        return UpstashJobStore(s)
    return MemoryJobStore()
