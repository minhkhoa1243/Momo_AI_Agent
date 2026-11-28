"""Đo thời gian + ghi log từng bước pipeline — công cụ debug chính của module.

Cách dùng:
    tracer = Tracer("compose")
    async with tracer.step("search_candidates", slot="tops") as s:
        ...
        s["n"] = len(result)          # ghi thêm chi tiết vào trace
    tracer.steps  -> list[TraceStep]  (trả về trong response khi DEBUG_TRACE=true)

Mọi bước đều được log ra stdout dạng:  outfit.compose step=search_candidates ms=12.3 ok=True n=8
Khi ghép vào repo B, có thể chuyển tiếp sang Langfuse bằng cách bọc Tracer.step bằng @observe của B.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager, contextmanager
from typing import Any

from .schemas import TraceStep

log = logging.getLogger("outfit")


class Tracer:
    def __init__(self, pipeline: str, request_id: str | None = None):
        self.pipeline = pipeline
        self.request_id = request_id
        self.steps: list[TraceStep] = []
        self._t0 = time.perf_counter()

    def _record(self, name: str, t0: float, ok: bool, detail: dict[str, Any]) -> None:
        ms = round((time.perf_counter() - t0) * 1000, 1)
        self.steps.append(TraceStep(name=name, ms=ms, ok=ok, detail=detail))
        extra = " ".join(f"{k}={v}" for k, v in detail.items())
        rid = f" rid={self.request_id}" if self.request_id else ""
        log.log(
            logging.INFO if ok else logging.WARNING,
            "outfit.%s step=%s ms=%.1f ok=%s%s %s",
            self.pipeline,
            name,
            ms,
            ok,
            rid,
            extra,
        )

    @asynccontextmanager
    async def step(self, name: str, **detail: Any):
        t0 = time.perf_counter()
        try:
            yield detail
        except Exception as e:
            detail["error"] = f"{type(e).__name__}: {e}"
            self._record(name, t0, False, detail)
            raise
        self._record(name, t0, True, detail)

    @contextmanager
    def sync_step(self, name: str, **detail: Any):
        t0 = time.perf_counter()
        try:
            yield detail
        except Exception as e:
            detail["error"] = f"{type(e).__name__}: {e}"
            self._record(name, t0, False, detail)
            raise
        self._record(name, t0, True, detail)

    def fail(self, name: str, error: str, **detail: Any) -> None:
        """Ghi một bước lỗi nhưng không raise (dùng khi có fallback)."""
        detail["error"] = error
        self._record(name, time.perf_counter(), False, detail)

    @property
    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self._t0) * 1000, 1)
