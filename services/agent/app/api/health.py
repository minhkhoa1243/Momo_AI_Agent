from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Query, Request

from app.outfit.deps import get_container as get_outfit_container

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    container = request.app.state.container
    count = await container.repo.count_products()
    outfit_container = getattr(request.app.state, "outfit_container", None) or get_outfit_container()
    agent_rt = getattr(container.orchestrator, "_agent_runtime", None)
    agent_mode = (
        "gemini_native_fc"
        if (agent_rt is not None and agent_rt.is_enabled and agent_rt.uses_native_gemini_fc)
        else ("structured_agent" if (agent_rt is not None and agent_rt.is_enabled) else "disabled")
    )
    fallback_connectors = [c.name for c in getattr(container.search_engine, "_fallback_connectors", []) if c.is_enabled]
    marketplace_conn = next(
        (
            c
            for c in (
                *container.connectors,
                *getattr(container.search_engine, "_fallback_connectors", []),
            )
            if c.name == "shopee_tiktok_search"
        ),
        None,
    )
    return {
        "status": "ok",
        "mode": container.settings.app_env,
        "llm_mode": container.settings.normalized_llm_mode,
        "gemini_enabled": container.settings.uses_gemini,
        "gemini_model": container.settings.gemini_model,
        "gemini_thinking_level": container.settings.gemini_thinking_level,
        "gemini_url_context_enabled": container.settings.uses_gemini,
        "openai_enabled": container.settings.uses_openai,
        "embedding_backend": container.llm.embedding_backend,
        "agent_runtime_enabled": bool(agent_rt is not None and agent_rt.is_enabled),
        "agent_runtime_mode": agent_mode,
        "non_affiliate_mode": not container.settings.enable_affiliate_connectors,
        "shopee_tiktok_search_enabled": bool(marketplace_conn and marketplace_conn.is_enabled),
        "shopee_tiktok_backends": list(getattr(marketplace_conn, "active_backends", [])),
        "harness2_enabled": container.settings.enable_harness2,
        "visual_browser_enabled": container.settings.enable_visual_browser_agent,
        "auth_enabled": bool(container.settings.agent_api_key),
        "llm_provider": container.llm.name,
        "llm_auto_rotate_providers": container.settings.llm_auto_rotate_providers,
        "db_backend": container.repo.name,
        "cache_backend": container.cache.name,
        "enabled_connectors": [c.name for c in container.connectors if c.is_enabled],
        "fallback_connectors": fallback_connectors,
        "api_budget": container.api_budget.snapshot() if getattr(container, "api_budget", None) else None,
        "key_pools": {
            name: pool.snapshot() for name, pool in getattr(container, "key_pools", {}).items() if pool.total_keys > 0
        },
        "catalog_count": count,
        "last_trace": container.observability.get_last_trace_summary(),
        "api_metrics": container.observability.get_api_metrics(),
        "component_health": container.observability.get_component_summary(),
        "outfit": outfit_container.describe(),
        "uptime_seconds": round(time.monotonic() - container.started_at, 2),
    }


@router.get("/v1/diagnostics/traces")
async def recent_traces(
    request: Request,
    limit: int = Query(default=15, ge=1, le=60),
    component: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return recent detailed per-step execution traces across chat, search, outfit studio, and extract."""
    container = request.app.state.container
    traces = container.observability.get_recent_traces(limit=limit, component=component)
    return {
        "status": "ok",
        "component": component,
        "count": len(traces),
        "traces": traces,
    }


@router.get("/v1/diagnostics/apis")
async def api_diagnostics(request: Request) -> dict[str, Any]:
    """Return per-endpoint latency/error metrics, component health, API budget, and key pool states."""
    container = request.app.state.container
    return {
        "status": "ok",
        "api_metrics": container.observability.get_api_metrics(),
        "component_health": container.observability.get_component_summary(),
        "api_budget": container.api_budget.snapshot() if getattr(container, "api_budget", None) else None,
        "key_pools": {
            name: pool.snapshot() for name, pool in getattr(container, "key_pools", {}).items() if pool.total_keys > 0
        },
    }


@router.get("/v1/metrics/unit-economics")
async def unit_economics(request: Request) -> dict[str, Any]:
    """
    B13 & B15: Real event metrics for pitch slide 13.2.
    Protected by AGENT_API_KEY in cloud mode (Review #3).
    """
    container = request.app.state.container
    summary = await container.repo.get_event_summary()
    return {
        "status": "ok",
        "monetization_model": "non_affiliate_direct_storefront",
        "metrics": summary,
        "assumptions": {
            "direct_brand_cpc_vnd": 800,
            "featured_local_brand_plan_vnd_month": 1_500_000,
            "pro_user_subscription_vnd_month": 49_000,
            "target_ai_cost_per_search_vnd": 100,
        },
    }
