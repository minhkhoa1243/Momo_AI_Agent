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
    """Tracks traces in Langfuse (when configured), in-memory diagnostics ring buffer, API metrics, and DB events (B13)."""

    def __init__(self, settings: Settings, repo: CatalogRepository, max_recent_traces: int = 60):
        self._repo = repo
        self._langfuse = None
        self._recent_traces: deque[dict[str, Any]] = deque(maxlen=max_recent_traces)
        self._api_stats: dict[str, dict[str, Any]] = {}
        self._total_api_requests = 0
        self._total_api_errors = 0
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

    def record_api_request(
        self,
        method: str,
        route: str,
        status_code: int,
        latency_ms: int,
        *,
        error: str | None = None,
    ) -> None:
        """Record lightweight per-endpoint latency, count, and error stats."""
        key = f"{method.upper()} {route}"
        now_iso = datetime.now(UTC).isoformat()
        self._total_api_requests += 1
        is_err = status_code >= 400 or bool(error)
        if is_err:
            self._total_api_errors += 1

        entry = self._api_stats.get(key)
        if entry is None:
            entry = {
                "route": key,
                "requests": 0,
                "errors_4xx": 0,
                "errors_5xx": 0,
                "total_latency_ms": 0,
                "max_latency_ms": 0,
                "last_status": status_code,
                "last_latency_ms": latency_ms,
                "last_error": None,
                "last_at": now_iso,
            }
            self._api_stats[key] = entry

        entry["requests"] += 1
        if 400 <= status_code < 500:
            entry["errors_4xx"] += 1
        elif status_code >= 500 or error:
            entry["errors_5xx"] += 1
        entry["total_latency_ms"] += max(0, int(latency_ms))
        entry["max_latency_ms"] = max(entry["max_latency_ms"], int(latency_ms))
        entry["last_status"] = status_code
        entry["last_latency_ms"] = int(latency_ms)
        entry["last_at"] = now_iso
        if error:
            entry["last_error"] = error[:300]
        elif status_code < 400:
            entry["last_error"] = None

    def get_api_metrics(self) -> dict[str, Any]:
        routes: list[dict[str, Any]] = []
        for entry in self._api_stats.values():
            reqs = max(1, entry["requests"])
            routes.append(
                {
                    "route": entry["route"],
                    "requests": entry["requests"],
                    "errors_4xx": entry["errors_4xx"],
                    "errors_5xx": entry["errors_5xx"],
                    "avg_latency_ms": round(entry["total_latency_ms"] / reqs, 1),
                    "max_latency_ms": entry["max_latency_ms"],
                    "last_status": entry["last_status"],
                    "last_latency_ms": entry["last_latency_ms"],
                    "last_error": entry["last_error"],
                    "last_at": entry["last_at"],
                }
            )
        routes.sort(key=lambda r: r["last_at"], reverse=True)
        return {
            "total_requests": self._total_api_requests,
            "total_errors": self._total_api_errors,
            "routes": routes,
        }

    def record_trace(self, trace: dict[str, Any]) -> None:
        """Store a detailed per-request execution trace in memory and emit a structured log line."""
        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "component": trace.get("component") or "chat",
            **trace,
        }
        self._recent_traces.appendleft(entry)
        errors = [s.get("error") for s in (entry.get("steps") or []) if isinstance(s, dict) and s.get("error")]
        logger.info(
            "[TELEMETRY] component=%s trace=%s mode=%s provider=%s model=%s latency_ms=%s results=%s fallback=%s failed_sources=%s step_errors=%s",
            entry.get("component"),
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

    def get_recent_traces(self, limit: int = 20, component: str | None = None) -> list[dict[str, Any]]:
        items = (
            [t for t in self._recent_traces if t.get("component") == component]
            if component
            else list(self._recent_traces)
        )
        clamped = max(1, min(limit, len(items) or 1))
        return items[:clamped]

    def get_component_summary(self) -> dict[str, dict[str, Any]]:
        """Latest trace snapshot per component (chat, search, outfit_compose, outfit_cutout, extract_url, etc.)."""
        summary: dict[str, dict[str, Any]] = {}
        for t in self._recent_traces:
            comp = str(t.get("component") or "chat")
            if comp in summary:
                continue
            step_errors = [s.get("error") for s in (t.get("steps") or []) if isinstance(s, dict) and s.get("error")]
            summary[comp] = {
                "trace_id": t.get("trace_id"),
                "timestamp": t.get("timestamp"),
                "pipeline_mode": t.get("pipeline_mode"),
                "latency_ms": t.get("latency_ms"),
                "result_count": t.get("result_count"),
                "error": t.get("error") or (step_errors[0] if step_errors else None),
            }
        return summary

    def get_last_trace_summary(self) -> dict[str, Any] | None:
        """Non-PII diagnostic summary of the most recent chat/search trace for /health."""
        if not self._recent_traces:
            return None
        last = next(
            (t for t in self._recent_traces if t.get("component", "chat") in {"chat", "search"}),
            self._recent_traces[0],
        )
        return {
            "component": last.get("component", "chat"),
            "trace_id": last.get("trace_id"),
            "timestamp": last.get("timestamp"),
            "pipeline_mode": last.get("pipeline_mode"),
            "turn_mode": last.get("turn_mode"),
            "routing_decision": last.get("routing_decision"),
            "llm_provider": last.get("llm_provider"),
            "gemini_model": last.get("gemini_model"),
            "fallback_reason": last.get("fallback_reason"),
            "api_budget": last.get("api_budget"),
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
