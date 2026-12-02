from __future__ import annotations

import logging
import re
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import chat, extract, health, local_agent, outfit, products
from app.config import Settings, get_settings
from app.container import build_container
from app.jobs.seed_demo import get_demo_products
from app.outfit.assets import ensure_local_assets
from app.outfit.config import OutfitSettings
from app.outfit.config import get_settings as get_outfit_settings
from app.outfit.deps import build_container as build_outfit_container
from app.outfit.deps import set_runtime_container
from app.outfit.router import router as outfit_studio_router

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    outfit_settings: OutfitSettings | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    if outfit_settings is not None:
        o_cfg = outfit_settings
    elif settings is not None:
        # Keep explicit Settings(...) overrides isolated in tests (avoid leaking ambient env keys)
        effective_gemini_key = cfg.all_gemini_api_keys[0] if cfg.uses_gemini else ""
        effective_openai_key = cfg.all_openai_api_keys[0] if cfg.uses_openai else ""
        base_o_cfg = get_outfit_settings()
        o_cfg = base_o_cfg.model_copy(
            update={
                "gemini_api_key": effective_gemini_key,
                "gemini_model": cfg.gemini_model,
                "openai_api_key": effective_openai_key,
                "openai_base_url": cfg.openai_base_url,
                "openai_model": cfg.openai_model,
                "supabase_url": cfg.supabase_url,
                "supabase_service_role_key": cfg.supabase_service_role_key,
                "storage_provider": base_o_cfg.storage_provider if cfg.uses_supabase else "local",
                "upstash_redis_rest_url": cfg.upstash_redis_rest_url,
                "upstash_redis_rest_token": cfg.upstash_redis_rest_token,
                "job_store": base_o_cfg.job_store if cfg.uses_upstash else "memory",
                "local_data_dir": base_o_cfg.local_data_dir
                if cfg.uses_supabase
                else (cfg.resolved_sqlite_path.parent / "outfit"),
            }
        )
    else:
        o_cfg = get_outfit_settings()
        updates: dict[str, object] = {}
        if cfg.uses_gemini and not o_cfg.gemini_api_key:
            updates["gemini_api_key"] = cfg.all_gemini_api_keys[0]
        elif not cfg.uses_gemini:
            updates["gemini_api_key"] = ""
        if cfg.uses_openai and not o_cfg.openai_api_key:
            updates["openai_api_key"] = cfg.all_openai_api_keys[0]
        elif not cfg.uses_openai:
            updates["openai_api_key"] = ""
        if not cfg.uses_gemini and not cfg.uses_openai and o_cfg.vision_provider in ("auto", "gemini", "openai"):
            updates["vision_provider"] = "heuristic"
        if updates:
            o_cfg = o_cfg.model_copy(update=updates)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        container = build_container(cfg)
        app.state.container = container

        # Auto-seed local SQLite catalog on first boot so local demo works immediately
        if container.repo.name == "sqlite":
            existing = await container.repo.count_products()
            if existing == 0:
                seeded = await container.repo.upsert_products(get_demo_products())
                logger.info("Auto-seeded %d demo products into local SQLite catalog.", seeded)

        # Build Role C outfit container wired to B's live DB/search/observability
        outfit_container = build_outfit_container(o_cfg, b_container=container)
        app.state.outfit_container = outfit_container
        set_runtime_container(outfit_container)
        if o_cfg.storage_provider == "local":
            made = await ensure_local_assets(
                outfit_container.storage,
                getattr(outfit_container.search, "products", []),
            )
            logger.info("Local outfit assets ready: %s", made)
        try:
            yield
        finally:
            set_runtime_container(None)

    app = FastAPI(
        title="MOMO AI Agent — Unified Python Backend (Role B + Role C)",
        version="0.2.0",
        description=(
            "Non-affiliate multi-source fashion search, Bayesian/chip ranking, cross-platform price comparison, "
            "Agentic Web Extractor, and Role C Outfit Studio (decompose, compose, mannequins, flat-lay, render)."
        ),
        lifespan=lifespan,
    )

    def _normalize_route_label(path: str) -> str:
        if path.startswith("/v1/products/groups/") and path.endswith("/compare"):
            return "/v1/products/groups/{group_id}/compare"
        if path.startswith("/v1/products/"):
            return "/v1/products/{product_id}"
        if path.startswith("/v1/outfit/render/"):
            return "/v1/outfit/render/{render_id}"
        if path.startswith("/v1/outfit/studio-ai/"):
            return "/v1/outfit/studio-ai/{job_id}"
        return re.sub(r"/[0-9a-fA-F]{12,}", "/{id}", path)

    @app.middleware("http")
    async def api_telemetry_middleware(request: Request, call_next):
        path = request.url.path
        track = request.method != "OPTIONS" and path.startswith("/v1/") and not path.startswith("/v1/diagnostics/")
        if not track:
            return await call_next(request)
        t0 = time.perf_counter()
        obs = getattr(getattr(request.app.state, "container", None), "observability", None)
        route_label = _normalize_route_label(path)
        try:
            response = await call_next(request)
        except Exception as exc:
            if obs is not None:
                obs.record_api_request(
                    request.method,
                    route_label,
                    500,
                    int((time.perf_counter() - t0) * 1000),
                    error=f"{type(exc).__name__}: {exc}",
                )
            raise
        if obs is not None:
            obs.record_api_request(
                request.method,
                route_label,
                response.status_code,
                int((time.perf_counter() - t0) * 1000),
                error=f"HTTP {response.status_code}" if response.status_code >= 400 else None,
            )
        return response

    @app.middleware("http")
    async def bearer_auth_middleware(request: Request, call_next):
        """
        Review #2 & #3: When AGENT_API_KEY is configured (cloud/production),
        protect ALL /v1/* routes with constant-time Bearer token comparison.
        `/health`, `/`, `/docs`, `/openapi.json`, `/static/*`, and CORS preflight OPTIONS stay reachable.
        """
        expected = cfg.agent_api_key
        if expected and request.method != "OPTIONS" and request.url.path.startswith("/v1/"):
            auth_header = request.headers.get("authorization", "")
            scheme, _, token = auth_header.partition(" ")
            if scheme.lower() != "bearer" or not secrets.compare_digest(token, expected):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Missing or invalid Bearer AGENT_API_KEY"},
                )
        return await call_next(request)

    # Register CORSMiddleware AFTER bearer_auth_middleware so Starlette's LIFO stack runs CORS outermost
    # (preflight OPTIONS succeeds and even 401 responses receive proper CORS headers).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Role B routes
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(products.router)
    app.include_router(extract.router)
    app.include_router(outfit.router)
    # Opt-in Local Agent (Harness² + Full Visual Browser Agent — deactivated by default)
    app.include_router(local_agent.router)
    # Role C routes (decompose, compose, render, mannequins, config, dev/upload)
    app.include_router(outfit_studio_router)

    if o_cfg.storage_provider == "local":
        o_cfg.local_data_dir.mkdir(parents=True, exist_ok=True)
        app.mount("/static", StaticFiles(directory=o_cfg.local_data_dir), name="static")

    @app.get("/")
    async def root():
        return {
            "service": "MOMO AI Agent Unified Backend (Role B + Role C)",
            "non_affiliate_mode": not cfg.enable_affiliate_connectors,
            "docs": "/docs",
            "health": "/health",
            "outfit_config": "/v1/outfit/config",
        }

    return app


app = create_app()
