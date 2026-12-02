"""Lắp ráp (dependency injection): đọc settings → tạo provider → tạo 3 service.

Đây là NƠI DUY NHẤT quyết định implementation nào được dùng. Test thay bằng bản giả qua
`app.dependency_overrides[get_container] = lambda: my_container`.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .adapters.product_search import BPipelineProductSearch, FixtureProductSearch
from .compose import ComposeService
from .config import OutfitSettings, get_settings
from .decompose import DecomposeService
from .flatlay import FlatlayService
from .mannequin import build_catalog
from .product_cutout import ProductCutoutService
from .providers.embedding import build_bg_remover, build_embedder
from .providers.jobstore import build_job_store
from .providers.loader import HttpImageLoader
from .providers.render import build_render_chain
from .providers.storage import build_storage
from .providers.vision import build_vision
from .render_service import RenderService
from .schemas import Mannequin
from .studio_generation import StudioGeneration
from .style_inspiration import StyleInspiration

log = logging.getLogger("outfit")

# Shared runtime container set by app.main lifespan so outfit routes reuse B's live DB/cache/observability.
_runtime_container: OutfitContainer | None = None


@dataclass
class OutfitContainer:
    settings: OutfitSettings
    storage: object
    loader: HttpImageLoader
    search: object
    catalog: dict[str, Mannequin]
    decompose: DecomposeService
    product_cutout: ProductCutoutService
    compose: ComposeService
    render: RenderService
    studio_generation: StudioGeneration
    flatlay: FlatlayService
    embedder_name: str
    shared_key_pool_wired: bool = False
    llm_providers_label: str = "none"

    def describe(self) -> dict[str, str]:
        """Provider đang dùng — trả ở GET /v1/outfit/config để debug cấu hình trên cloud."""
        return {
            "vision": self.decompose.vision.name,
            "render_chain": ",".join(
                f"{p.name}{'' if p.available() else '(chưa cấu hình)'}" for p in self.render.chain
            ),
            "product_search": self.search.name,  # type: ignore[attr-defined]
            "storage": self.storage.name,  # type: ignore[attr-defined]
            "job_store": getattr(self.render.store, "name", "?"),
            "bg_remover": self.render.bg_remover.name,
            "image_embedder": self.embedder_name,
            "image_model": self.settings.effective_image_model or "none",
            "studio_ai_image_enabled": str(self.studio_generation.image_enabled).lower(),
            "studio_ai_3d_meshy_enabled": str(self.studio_generation.meshy is not None).lower(),
            "shared_key_pool": str(self.shared_key_pool_wired).lower(),
            "llm_providers": self.llm_providers_label,
            "vertex_credits_wired": str(bool(self.settings.all_vertex_api_keys)).lower(),
            "render_timeout_s": str(self.settings.render_timeout_s),
        }


def _make_b_event_emitter(observability: Any):
    """Bridge C's synchronous RenderService.emit_event into B's async ObservabilityService (B13)."""

    async def _safe_log(event_type: str, payload: dict[str, Any]) -> None:
        try:
            await observability.log_event(event_type, payload)
        except Exception as exc:
            log.warning("Failed to persist outfit event '%s': %s", event_type, exc)

    def _emit(event_type: str, payload: dict[str, Any]) -> None:
        log.info("event %s %s", event_type, payload)
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_safe_log(event_type, payload))
        except RuntimeError:
            pass

    return _emit


def build_container(s: OutfitSettings | None = None, b_container: Any = None) -> OutfitContainer:
    s = s or get_settings()
    storage = build_storage(s)
    loader = HttpImageLoader(storage, s.image_fetch_timeout_s)
    store = build_job_store(s)

    if s.product_search == "b_pipeline":
        if b_container is not None:
            search: Any = BPipelineProductSearch(
                search_engine=b_container.search_engine,
                ranking_engine=b_container.ranking_engine,
                repo=b_container.repo,
            )
        else:
            search = BPipelineProductSearch()
    else:
        search = FixtureProductSearch(image_url_for=lambda pid: storage.public_url(f"products/{pid}.png"))

    emit_event = _make_b_event_emitter(b_container.observability) if b_container is not None else None
    shared_llm = b_container.llm if b_container is not None else None
    gemini_pool = b_container.key_pools.get("gemini") if b_container is not None else None
    observability = b_container.observability if b_container is not None else None
    bg = build_bg_remover(s)
    flatlay = FlatlayService(loader, storage)
    catalog = {m.id: m for m in build_catalog(storage.public_url)}
    c = OutfitContainer(
        settings=s,
        storage=storage,
        loader=loader,
        search=search,
        catalog=catalog,
        decompose=DecomposeService(
            build_vision(s, key_pool=gemini_pool, fallback_llm=shared_llm),
            loader,
            storage,
            bg,
            s,
        ),
        product_cutout=ProductCutoutService(
            loader,
            storage,
            bg,
            llm=shared_llm,
            settings=s,
            repo=b_container.repo if b_container is not None else None,
            key_pool=gemini_pool,
        ),
        compose=ComposeService(
            search,
            flatlay,
            store,
            s,
            StyleInspiration(
                shared_llm,
                (b_container.settings.all_serper_api_keys[0] if b_container.settings.all_serper_api_keys else "")
                if b_container is not None
                else "",
                image_loader=loader,
            ),
        ),
        render=RenderService(
            build_render_chain(s, key_pool=gemini_pool),
            loader,
            storage,
            store,
            bg,
            flatlay,
            catalog,
            s,
            emit_event=emit_event,
        ),
        studio_generation=StudioGeneration(
            s,
            storage,
            loader,
            store,
            key_pool=gemini_pool,
            observability=observability,
        ),
        flatlay=flatlay,
        embedder_name=s.image_embedder,  # embedder chỉ khởi tạo trong job (CLIP nặng)
        shared_key_pool_wired=bool(gemini_pool is not None and getattr(gemini_pool, "total_keys", 0) > 0),
        llm_providers_label=getattr(shared_llm, "name", "none") if shared_llm is not None else "none",
    )
    log.info("outfit providers: %s", c.describe())
    return c


def set_runtime_container(c: OutfitContainer | None) -> None:
    global _runtime_container
    _runtime_container = c


@lru_cache
def _default_container() -> OutfitContainer:
    return build_container()


def get_container() -> OutfitContainer:
    if _runtime_container is not None:
        return _runtime_container
    return _default_container()


def get_embedder(s: OutfitSettings | None = None):
    return build_embedder(s or get_settings())
