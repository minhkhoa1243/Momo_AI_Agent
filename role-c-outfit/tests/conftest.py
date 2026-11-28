"""Mọi test chạy ở chế độ local, thư mục dữ liệu tạm, không gọi mạng, không tốn tiền."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.outfit.assets import ensure_local_assets
from app.outfit.config import OutfitSettings
from app.outfit.deps import build_container, get_container


@pytest.fixture
def settings(tmp_path) -> OutfitSettings:
    return OutfitSettings(
        _env_file=None,
        vision_provider="heuristic",
        render_providers="local",
        product_search="fixtures",
        storage_provider="local",
        job_store="memory",
        local_data_dir=tmp_path / "data",
        public_base_url="http://testserver",
        debug_trace=True,
    )


@pytest.fixture
async def container(settings):
    c = build_container(settings)
    await ensure_local_assets(c.storage, c.search.products)
    return c


@pytest.fixture
def client(container):
    from fastapi.staticfiles import StaticFiles

    from app.main import app

    app.dependency_overrides[get_container] = lambda: container
    app.router.routes = [r for r in app.router.routes if getattr(r, "name", "") != "static"]
    app.mount("/static", StaticFiles(directory=container.settings.local_data_dir), name="static")
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
