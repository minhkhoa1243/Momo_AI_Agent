from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request

from app.outfit.deps import get_container as get_outfit_container

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    container = request.app.state.container
    count = await container.repo.count_products()
    outfit_container = getattr(request.app.state, "outfit_container", None) or get_outfit_container()
    return {
        "status": "ok",
        "mode": container.settings.app_env,
        "llm_mode": container.settings.normalized_llm_mode,
        "gemini_enabled": container.settings.uses_gemini,
        "openai_enabled": container.settings.uses_openai,
        "non_affiliate_mode": not container.settings.enable_affiliate_connectors,
        "harness2_enabled": container.settings.enable_harness2,
        "visual_browser_enabled": container.settings.enable_visual_browser_agent,
        "auth_enabled": bool(container.settings.agent_api_key),
        "llm_provider": container.llm.name,
        "db_backend": container.repo.name,
        "cache_backend": container.cache.name,
        "enabled_connectors": [c.name for c in container.connectors if c.is_enabled],
        "catalog_count": count,
        "outfit": outfit_container.describe(),
        "uptime_seconds": round(time.monotonic() - container.started_at, 2),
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
