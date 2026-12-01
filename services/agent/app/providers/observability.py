from __future__ import annotations

import logging
import uuid
from typing import Any

from app.config import Settings
from app.providers.database import CatalogRepository

logger = logging.getLogger(__name__)


class ObservabilityService:
    """Tracks traces in Langfuse (when configured) + persists unit-economics events (B13)."""

    def __init__(self, settings: Settings, repo: CatalogRepository):
        self._repo = repo
        self._langfuse = None
        if settings.langfuse_public_key and settings.langfuse_secret_key:
            try:
                from langfuse import Langfuse

                self._langfuse = Langfuse(
                    public_key=settings.langfuse_public_key,
                    secret_key=settings.langfuse_secret_key,
                    host=settings.langfuse_host,
                )
            except Exception as exc:
                logger.warning("Langfuse unavailable (%s); continuing with DB event telemetry.", exc)

    def new_trace_id(self) -> str:
        return uuid.uuid4().hex[:16]

    async def log_search(
        self,
        trace_id: str,
        query: str,
        latency_ms: int,
        estimated_cost_vnd: int,
        result_count: int,
        failed_sources: list[str],
        user_id: str | None = None,
    ) -> None:
        payload = {
            "trace_id": trace_id,
            "query": query,
            "latency_ms": latency_ms,
            "estimated_cost_vnd": estimated_cost_vnd,
            "result_count": result_count,
            "failed_sources": failed_sources,
        }
        try:
            await self._repo.record_event("search", payload, user_id=user_id)
        except Exception as exc:
            logger.warning("Failed to record search event (%s); continuing stream.", exc)
        if self._langfuse is not None:
            try:
                self._langfuse.trace(
                    id=trace_id,
                    name="momo_search",
                    user_id=user_id,
                    input={"query": query},
                    output={"result_count": result_count, "failed_sources": failed_sources},
                    metadata={"latency_ms": latency_ms, "estimated_cost_vnd": estimated_cost_vnd},
                )
            except Exception as exc:
                logger.debug("Langfuse trace failed: %s", exc)

    async def log_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        try:
            await self._repo.record_event(event_type, payload, user_id=user_id, session_id=session_id)
        except Exception as exc:
            logger.warning("Failed to record '%s' event (%s).", event_type, exc)
