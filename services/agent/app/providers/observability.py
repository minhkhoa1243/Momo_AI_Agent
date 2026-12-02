from __future__ import annotations

import logging
import uuid
from collections import deque
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.providers.database import CatalogRepository

logger = logging.getLogger(__name__)


class ObservabilityService:
    """Tracks traces in Langfuse (when configured), in-memory diagnostics ring buffer, and DB events (B13)."""

    def __init__(self, settings: Settings, repo: CatalogRepository, max_recent_traces: int = 40):
        self._repo = repo
        self._langfuse = None
        self._recent_traces: deque[dict[str, Any]] = deque(maxlen=max_recent_traces)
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

    def record_trace(self, trace: dict[str, Any]) -> None:
        """Store a detailed per-request execution trace in memory and emit a structured log line."""
        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            **trace,
        }
        self._recent_traces.appendleft(entry)
        errors = [s.get("error") for s in (entry.get("steps") or []) if isinstance(s, dict) and s.get("error")]
        logger.info(
            "[TELEMETRY] trace=%s mode=%s provider=%s model=%s latency_ms=%s results=%s fallback=%s failed_sources=%s step_errors=%s",
            entry.get("trace_id"),
            entry.get("pipeline_mode"),
            entry.get("llm_provider"),
            entry.get("gemini_model"),
            entry.get("latency_ms"),
            entry.get("result_count"),
            entry.get("fallback_reason"),
            entry.get("failed_sources"),
            errors,
        )

    def get_recent_traces(self, limit: int = 20) -> list[dict[str, Any]]:
        clamped = max(1, min(limit, len(self._recent_traces) or 1))
        return list(self._recent_traces)[:clamped]

    def get_last_trace_summary(self) -> dict[str, Any] | None:
        """Non-PII diagnostic summary of the most recent chat/search trace for /health."""
        if not self._recent_traces:
            return None
        last = self._recent_traces[0]
        return {
            "trace_id": last.get("trace_id"),
            "timestamp": last.get("timestamp"),
            "pipeline_mode": last.get("pipeline_mode"),
            "routing_decision": last.get("routing_decision"),
            "llm_provider": last.get("llm_provider"),
            "gemini_model": last.get("gemini_model"),
            "fallback_reason": last.get("fallback_reason"),
            "latency_ms": last.get("latency_ms"),
            "result_count": last.get("result_count"),
            "cache_hit": last.get("cache_hit"),
            "intent_snapshot": last.get("intent_snapshot"),
            "connector_stats": last.get("connector_stats", []),
            "ranking_diagnostics": last.get("ranking_diagnostics"),
            "failed_sources": last.get("failed_sources", []),
            "steps": [
                {
                    "stage": s.get("stage"),
                    "result_count": s.get("result_count"),
                    "latency_ms": s.get("latency_ms"),
                    "error": s.get("error"),
                }
                for s in (last.get("steps") or [])
                if isinstance(s, dict)
            ],
        }

    async def log_search(
        self,
        trace_id: str,
        query: str,
        latency_ms: int,
        estimated_cost_vnd: int,
        result_count: int,
        failed_sources: list[str],
        user_id: str | None = None,
        telemetry: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "trace_id": trace_id,
            "query": query,
            "latency_ms": latency_ms,
            "estimated_cost_vnd": estimated_cost_vnd,
            "result_count": result_count,
            "failed_sources": failed_sources,
        }
        if telemetry:
            payload["pipeline_mode"] = telemetry.get("pipeline_mode")
            payload["gemini_model"] = telemetry.get("gemini_model")
            payload["fallback_reason"] = telemetry.get("fallback_reason")
            payload["steps"] = telemetry.get("steps", [])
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
                    metadata={
                        "latency_ms": latency_ms,
                        "estimated_cost_vnd": estimated_cost_vnd,
                        "pipeline_mode": (telemetry or {}).get("pipeline_mode"),
                        "fallback_reason": (telemetry or {}).get("fallback_reason"),
                    },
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
