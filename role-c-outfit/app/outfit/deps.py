"""Lắp ráp (dependency injection): đọc settings → tạo provider → tạo 3 service.

Đây là NƠI DUY NHẤT quyết định implementation nào được dùng. Test thay bằng bản giả qua
`app.dependency_overrides[get_container] = lambda: my_container`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from .adapters.product_search import BPipelineProductSearch, FixtureProductSearch
from .compose import ComposeService
from .config import OutfitSettings, get_settings
from .decompose import DecomposeService
from .flatlay import FlatlayService
from .mannequin import build_catalog
from .providers.embedding import build_bg_remover, build_embedder
from .providers.jobstore import build_job_store
from .providers.loader import HttpImageLoader
from .providers.render import build_render_chain
from .providers.storage import build_storage
from .providers.vision import build_vision
from .render_service import RenderService
from .schemas import Mannequin

log = logging.getLogger("outfit")


@dataclass
class OutfitContainer:
    settings: OutfitSettings
    storage: object
    loader: HttpImageLoader
    search: object
    catalog: dict[str, Mannequin]
    decompose: DecomposeService
    compose: ComposeService
    render: RenderService
    flatlay: FlatlayService
    embedder_name: str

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
            "render_timeout_s": str(self.settings.render_timeout_s),
        }


def build_container(s: OutfitSettings | None = None) -> OutfitContainer:
    s = s or get_settings()
    storage = build_storage(s)
    loader = HttpImageLoader(storage, s.image_fetch_timeout_s)
    store = build_job_store(s)
    if s.product_search == "b_pipeline":
        search = BPipelineProductSearch()
    else:
        search = FixtureProductSearch(image_url_for=lambda pid: storage.public_url(f"products/{pid}.png"))
    bg = build_bg_remover(s)
    flatlay = FlatlayService(loader, storage)
    catalog = {m.id: m for m in build_catalog(storage.public_url)}
    c = OutfitContainer(
        settings=s,
        storage=storage,
        loader=loader,
        search=search,
        catalog=catalog,
        decompose=DecomposeService(build_vision(s), loader, storage, bg, s),
        compose=ComposeService(search, flatlay, store, s),
        render=RenderService(build_render_chain(s), loader, storage, store, bg, flatlay, catalog, s),
        flatlay=flatlay,
        embedder_name=s.image_embedder,  # embedder chỉ khởi tạo trong job (CLIP nặng)
    )
    log.info("outfit providers: %s", c.describe())
    return c


@lru_cache
def get_container() -> OutfitContainer:
    return build_container()


def get_embedder(s: OutfitSettings | None = None):
    return build_embedder(s or get_settings())
